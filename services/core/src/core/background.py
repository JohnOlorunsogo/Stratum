"""Background: the relay, the event readers and scheduled cleaning.

python -m core.background            run everything
python -m core.background replay R   try the held events of reader R again
"""

import asyncio
import contextlib
import signal
import sys
from collections.abc import Awaitable, Callable

import valkey.asyncio as valkey

from core.collaboration.activity import ActivityFeed
from core.collaboration.following import ApprovalsFollow
from core.file.cleaning import erase, forget_uploads
from core.file.following import FilesOfTasks
from core.file.previews import draw_next
from core.file.scan import scan_next
from core.identity import operator_view
from core.identity.buying import tell_of_the_end
from core.identity.joining import recheck_domains
from core.identity.organizations import MembershipGrants
from core.identity.public import remind_of_closing
from core.identity.teams import TeamGrants
from core.kit import logs, measures, tracing
from core.kit.config import settings
from core.kit.db import engine
from core.kit.events import Reader, Relay, clean_up
from core.kit.logs import log
from core.kit.pulse import Pulse
from core.kit.runtime import Runtime
from core.notification.following import ForgetPeople, NoticeWriter
from core.notification.jobs import forget_old as forget_notices
from core.notification.jobs import remind, send_emails, send_pushes
from core.notification.push import Pusher
from core.notification.service import MailSender
from core.platform import audit_log, closing, exports, subscriptions
from core.platform.audit_log import AuditWriter
from core.platform.subscriptions import PeopleChange
from core.realtime import RealtimeFeed
from core.time_budget.budgets import BudgetWatch
from core.time_budget.leaving import LeaversTime
from core.time_budget.purging import PurgedProjects
from core.work.approved import ApprovedMilestones
from core.work.bulk import forget_old
from core.work.grants import ProjectGrants
from core.work.guests import GuestPlaces
from core.work.history import prepare_months
from core.work.leaving import Leavers
from core.work.repeats import make_due
from core.work.trash import empty

# How often the relay looks for new events. The look is one small index read.
RELAY_IDLE = 0.02
# Readers are woken by the relay. They also look by themselves, in case another process relayed.
READER_IDLE = 1.0
# Every reader and the topics it follows
READERS = {
    r.name: r.topics
    for r in (
        MembershipGrants,
        TeamGrants,
        Leavers,
        GuestPlaces,
        LeaversTime,
        PurgedProjects,
        BudgetWatch,
        ProjectGrants,
        FilesOfTasks,
        ActivityFeed,
        ApprovalsFollow,
        ApprovedMilestones,
        NoticeWriter,
        ForgetPeople,
        RealtimeFeed,
        MailSender,
        AuditWriter,
        PeopleChange,
    )
}


async def _forever(
    name: str,
    step: Callable[[], Awaitable[int]],
    *,
    idle: float,
    pulse: Pulse,
    wake: asyncio.Event | None = None,
) -> None:
    """Run a step again at once while it finds work. Back off while it fails."""
    wait = 1.0
    while True:
        try:
            if wake is not None:
                # Before the step, so a wake-up that arrives during it is not lost
                wake.clear()
            found = await step()
            wait = 1.0
            await pulse.ran(name, idle)
            if found:
                continue
            if wake is None:
                await asyncio.sleep(idle)
            else:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(wake.wait(), idle)
        except Exception as e:
            log.exception("background step failed", extra={"step": name, "retry_in": wait})
            await pulse.failed(name, idle, e)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 30.0)


async def main(argv: list[str]) -> None:
    s = settings()
    logs.configure(s.cell)
    tracing.configure("background", s.otlp_endpoint)
    measures.serve(s.metrics_port)
    run = await Runtime.start()
    relay_engine = engine(s.relay_database_url)
    bus = valkey.Valkey.from_url(s.valkey_url, socket_timeout=2, socket_connect_timeout=2)

    membership = MembershipGrants(relay_engine, run.db)
    projects = ProjectGrants(relay_engine, run.db)
    teams = TeamGrants(relay_engine, run.db)
    membership.authz = projects.authz = teams.authz = run.authz
    feed = RealtimeFeed(relay_engine, run.db)
    feed.bus = bus
    mail = MailSender(relay_engine, run.db)
    mail.runtime = run
    leavers = Leavers(relay_engine, run.db)
    leavers.runtime = run
    milestones = ApprovedMilestones(relay_engine, run.db)
    milestones.runtime = run
    guests = GuestPlaces(relay_engine, run.db)
    guests.runtime = run
    watch = BudgetWatch(relay_engine, run.db)
    watch.runtime = run
    activity = ActivityFeed(relay_engine, run.db)
    activity.runtime = run
    approvals = ApprovalsFollow(relay_engine, run.db)
    approvals.runtime = run
    notice_writer = NoticeWriter(relay_engine, run.db)
    notice_writer.runtime = run
    task_files = FilesOfTasks(relay_engine, run.db)
    task_files.runtime = run
    purged = PurgedProjects(relay_engine, run.db)
    purged.runtime = run
    readers: list[Reader] = [
        membership,
        teams,
        leavers,
        guests,
        LeaversTime(relay_engine, run.db),
        purged,
        watch,
        projects,
        task_files,
        activity,
        approvals,
        milestones,
        notice_writer,
        ForgetPeople(relay_engine, run.db),
        feed,
        mail,
        AuditWriter(relay_engine, run.db),
        PeopleChange(relay_engine, run.db),
    ]
    assert {r.name for r in readers} == set(READERS)  # noqa: S101

    if argv[:1] == ["replay"]:
        reader = next(r for r in readers if r.name == argv[1])
        worked, failed = await reader.replay_held()
        log.info("replayed held events", extra={"worked": worked, "still_failing": failed})
        return

    async def look() -> int:
        return await measures.look(relay_engine)

    async def clean() -> int:
        await clean_up(relay_engine)
        await operator_view.forget_old(run.db)
        return 0

    async def prepare_history() -> int:
        await prepare_months(relay_engine)
        return 0

    async def empty_trash() -> int:
        return await empty(relay_engine, run.db)

    async def forget_bulk_changes() -> int:
        return await forget_old(relay_engine)

    async def forget_old_notices() -> int:
        return await forget_notices(relay_engine)

    async def send_notices() -> int:
        return await send_emails(relay_engine, run)

    pusher = Pusher(s)

    async def push_notices() -> int:
        return await send_pushes(relay_engine, run, pusher)

    async def remind_people() -> int:
        return await remind(relay_engine, run)

    async def repeat_tasks() -> int:
        await make_due(relay_engine, run)
        return 0

    async def scan() -> int:
        return await scan_next(relay_engine, run)

    async def draw() -> int:
        return await draw_next(relay_engine, run)

    async def erase_files() -> int:
        return await erase(relay_engine, run)

    async def end_uploads() -> int:
        return await forget_uploads(relay_engine, run)

    async def check_audit_log() -> int:
        if await audit_log.check_is_due(relay_engine):
            await audit_log.check(relay_engine)
        return 0

    async def bill_people() -> int:
        return await subscriptions.count_people(relay_engine, run)

    async def follow_payments() -> int:
        return await subscriptions.follow_again(relay_engine, run)

    async def make_exports() -> int:
        return await exports.make_next(relay_engine, run)

    async def forget_exports() -> int:
        return await exports.forget_old(relay_engine, run)

    async def erase_organizations() -> int:
        return await closing.erase_closed(relay_engine, run)

    async def tell_of_closing() -> int:
        return await remind_of_closing(relay_engine, run)

    async def tell_of_ends() -> int:
        return await tell_of_the_end(relay_engine, run.db)

    async def check_domains() -> int:
        await recheck_domains(run.db, await operator_view.domains_due(relay_engine))
        return 0

    await run.storage.prepare()
    log.info("background started")
    relay, pulse = Relay(relay_engine), Pulse(relay_engine)
    await pulse.begin()
    wakes = {r.name: asyncio.Event() for r in readers}

    async def publish() -> int:
        found = await relay.run_once()
        if found:
            for wake in wakes.values():
                wake.set()
        return found

    tasks = [asyncio.create_task(_forever("relay", publish, idle=RELAY_IDLE, pulse=pulse))]
    tasks += [
        asyncio.create_task(
            _forever(r.name, r.run_once, idle=READER_IDLE, pulse=pulse, wake=wakes[r.name])
        )
        for r in readers
    ]
    tasks += [
        asyncio.create_task(_forever(name, job, idle=idle, pulse=pulse))
        for name, job, idle in (
            ("measurements", look, 15),
            ("clean up", clean, 3600),
            ("trash", empty_trash, 24 * 3600),
            ("bulk changes", forget_bulk_changes, 3600),
            ("old notices", forget_old_notices, 24 * 3600),
            ("notice emails", send_notices, 5),
            ("pushes", push_notices, 2),
            ("reminders", remind_people, 60),
            ("repeating tasks", repeat_tasks, 3600),
            ("history months", prepare_history, 24 * 3600),
            # Two, so one large file does not keep everyone else's waiting
            ("scan 1", scan, 1),
            ("scan 2", scan, 1),
            ("previews", draw, 1),
            # Two here as well
            ("exports 1", make_exports, 5),
            ("exports 2", make_exports, 5),
            ("old exports", forget_exports, 600),
            ("erase files", erase_files, 60),
            ("unfinished uploads", end_uploads, 3600),
            ("audit check", check_audit_log, 3600),
            ("domain check", check_domains, 3600),
            ("people paid for", bill_people, 30),
            ("subscriptions", follow_payments, 600),
            ("ends of plans", tell_of_ends, 3600),
            ("closing soon", tell_of_closing, 3600),
            ("closed organizations", erase_organizations, 3600),
        )
    ]
    tasks += [
        asyncio.create_task(_forever(f"{r.name} retry", r.retry, idle=300, pulse=pulse))
        for r in readers
    ]
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    await stop.wait()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await bus.aclose()
    await pusher.close()
    await relay_engine.dispose()
    await run.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
