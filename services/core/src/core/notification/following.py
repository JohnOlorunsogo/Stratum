"""Turns what happened into notices for whom it concerns.

Whether someone may still see a thing is asked when it is shown or sent, not here: access given
together with a task can arrive a moment after it."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from core.collaboration.public import (
    APPROVAL_DECIDED,
    APPROVAL_REQUESTED,
    COMMENT_ADDED,
    COMMENT_CHANGED,
    thread_people,
)
from core.file.public import file_facts
from core.identity.public import ACCOUNT_DELETED
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.notification import choices, notices
from core.notification.notices import News
from core.notification.showing import shown_to_clients
from core.time_budget.public import (
    SHEET_APPROVED,
    SHEET_RETURNED,
    SHEET_SUBMITTED,
    THRESHOLD_REACHED,
)
from core.work.public import (
    PROJECT_PURGED,
    TASK_PURGED,
    clients_on,
    leaders,
    task_facts,
    task_people,
)

_SHEETS = {
    SHEET_SUBMITTED.name: "submitted", SHEET_APPROVED.name: "approved",
    SHEET_RETURNED.name: "returned",
}  # fmt: skip

# A new installation of this reader begins at the first event ever. Nobody wants to hear of those
NEWS = timedelta(days=3)


class NoticeWriter(Reader):
    name = "notification.notices"
    topics = ("work.events", "collab.events", "time.events")
    module = Module.NOTIFICATION
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type.startswith("work.task."):
            await choices.know(tx, {UUID(p) for p in event.data.get("people", ())})
        if event.type == TASK_PURGED.name:
            await tx.run(
                "DELETE FROM notification.notice WHERE org_id = :org AND project_id = :p"
                " AND about = 'task' AND about_ids = ARRAY[CAST(:id AS uuid)]",
                org=event.orgid, p=UUID(event.partitionkey), id=UUID(event.subject),
            )  # fmt: skip
        if event.type == PROJECT_PURGED.name:
            for table in ("notice", "choice"):
                await tx.run(
                    f"DELETE FROM notification.{table} WHERE org_id = :org AND project_id = :p",  # noqa: S608
                    org=event.orgid, p=UUID(event.subject),
                )  # fmt: skip
        if datetime.fromisoformat(event.time) < datetime.now(UTC) - NEWS:
            return
        if event.type in ("work.task.created", "work.task.changed"):
            await self._task(tx, event)
        elif event.type in (COMMENT_ADDED.name, COMMENT_CHANGED.name):
            await self._comment(tx, event)
        elif event.type in (APPROVAL_REQUESTED.name, APPROVAL_DECIDED.name):
            await self._approval(tx, event)
        elif event.type in _SHEETS:
            what = _SHEETS[event.type]
            people = (
                await leaders(self.runtime, event.orgid, UUID(event.partitionkey))
                if what == "submitted"
                else {UUID(p) for p in event.data["people"]}
            )
            await self._tell(
                tx, event, people,
                News(
                    kind="approval", what=what, project_id=UUID(event.partitionkey),
                    about="timesheet", about_id=UUID(event.subject),
                ),
            )  # fmt: skip
        elif event.type == THRESHOLD_REACHED.name:
            project_id = UUID(event.partitionkey)
            await notices.tell(
                tx, await leaders(self.runtime, event.orgid, project_id),
                News(
                    kind="budget", what=str(event.data["percent"]), project_id=project_id,
                    about="project", about_id=project_id,
                ),
                # Whoever logged the last hour did not do this on purpose
                actor=None, at=datetime.fromisoformat(event.time),
            )  # fmt: skip

    async def _tell(
        self, tx: Tx, event: Envelope, people: set[UUID], news: News, *, clients: bool = False
    ) -> None:
        await notices.tell(
            tx, people, news, actor=event.actorid, at=datetime.fromisoformat(event.time),
            clients=clients,
        )  # fmt: skip

    async def _approval(self, tx: Tx, event: Envelope) -> None:
        d, project_id = event.data, UUID(event.partitionkey)
        asked = event.type == APPROVAL_REQUESTED.name
        news = News(
            kind="client", what="asked" if asked else d["standing"], project_id=project_id,
            about=d["about"], about_id=UUID(d["about_id"]),
        )  # fmt: skip
        if asked:
            people = await clients_on(self.runtime, event.orgid, project_id)
        else:
            people = await leaders(self.runtime, event.orgid, project_id) | {UUID(d["asked_by"])}
        await self._tell(tx, event, people, news, clients=asked)

    async def _task(self, tx: Tx, event: Envelope) -> None:
        task_id, project_id = UUID(event.subject), UUID(event.partitionkey)
        changed = set(event.data["changed"])
        # Those of the version before this one carry none
        given = {UUID(p) for p in event.data.get("given_to", ())}
        await self._tell(
            tx, event, given,
            News(kind="assigned", project_id=project_id, about="task", about_id=task_id),
        )  # fmt: skip
        if "waits_for_client" in changed:
            now = (await task_facts(self.runtime, event.orgid, [task_id])).get(task_id)
            if now and now.waits_for_client:
                await self._tell(
                    tx, event, await clients_on(self.runtime, event.orgid, project_id),
                    News(
                        kind="client", what="waiting", project_id=project_id, about="task",
                        about_id=task_id,
                    ),
                    clients=True,
                )  # fmt: skip
        if changed.isdisjoint({"status_id", "due_on"}):
            return
        # Who just got it reads all of it anyway
        others = await task_people(self.runtime, event.orgid, task_id) - given
        if "status_id" in changed:
            await self._tell(
                tx, event, others,
                News(kind="status", project_id=project_id, about="task", about_id=task_id),
            )  # fmt: skip
        if "due_on" in changed:
            await self._tell(
                tx, event, others,
                News(
                    kind="due", what="moved", project_id=project_id, about="task",
                    about_id=task_id,
                ),
            )  # fmt: skip

    async def _comment(self, tx: Tx, event: Envelope) -> None:
        d, project_id = event.data, UUID(event.partitionkey)
        about_id = UUID(d["about_id"])
        news = News(
            kind="mentioned", project_id=project_id, about=d["about"], about_id=about_id,
            comment_id=UUID(event.subject),
        )  # fmt: skip
        named = {UUID(p) for p in d["mentioned"]}
        clients = set[UUID]()
        if d["audience"] == "client":
            clients = await clients_on(self.runtime, event.orgid, project_id)
        # Only of what they can see. That there is something else is not theirs to know
        shown = d["about"] == "project" or (project_id, about_id) in await shown_to_clients(
            self.runtime, event.orgid, [project_id]
        )
        told = clients if shown else set[UUID]()
        await self._tell(tx, event, named - clients, news)
        await self._tell(tx, event, named & told, news, clients=True)
        if event.type == COMMENT_CHANGED.name:
            return
        others = await thread_people(self.runtime, event.orgid, UUID(d["thread"]))
        if d["about"] == "task":
            others |= await task_people(self.runtime, event.orgid, about_id)
        elif d["about"] == "file":
            file = (await file_facts(self.runtime, event.orgid, [about_id])).get(about_id)
            others |= {file.uploaded_by} if file else set()
        else:
            others |= await leaders(self.runtime, event.orgid, project_id)
        if event.actorid in clients:
            # A client waits for an answer, and they are who gives it
            others |= await leaders(self.runtime, event.orgid, project_id)
        news = news.model_copy(update={"kind": "commented"})
        await self._tell(tx, event, others - clients - named, news)
        # All of them, because everyone there reads the same portal
        await self._tell(tx, event, told - named, news, clients=True)


class ForgetPeople(Reader):
    """Whoever deletes their account leaves none of their notifications behind."""

    name = "notification.forget_people"
    topics = ("identity.events",)
    module = Module.NOTIFICATION

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != ACCOUNT_DELETED.name:
            return
        for table in ("notice", "choice", "person"):
            await tx.run(
                f"DELETE FROM notification.{table} WHERE org_id = :org AND user_id = :who",  # noqa: S608
                org=event.orgid, who=UUID(event.subject),
            )  # fmt: skip
