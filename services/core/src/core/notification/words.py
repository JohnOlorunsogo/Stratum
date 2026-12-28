"""What an email says about notices. The screens have words of their own."""

from collections.abc import Sequence
from datetime import date
from html import escape
from uuid import UUID

from core.identity.public import Mail, letter
from core.kit.config import settings
from core.notification.notices import Notice
from core.notification.push import Push
from core.notification.showing import NoticeView, Subject

# In one email, and in one notice. The rest is only counted
MOST_NOTICES = 30
_MOST_SUBJECTS = 5
_MANY = {"task": "milestones", "file": "files"}


def _short(name: str) -> str:
    # Names are chosen by others. Kept short, so they cannot carry a message
    name = " ".join(name.split())
    return name if len(name) <= 80 else f"{name[:79]}…"


def _day(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def _who(n: NoticeView) -> str:
    names = [_short(a) for a in n.actors] or ["Someone"]
    if len(names) <= 2:
        return " and ".join(names)
    return f"{names[0]} and {len(names) - 1} others"


def _things(n: Notice, one: str, many: str) -> str:
    return one if n.count == 1 else f"{n.count} {many}"


def headline(n: NoticeView) -> str:
    who, first = _who(n), n.subjects[0]
    name = f"“{_short(first.title)}”" if first.title else "a task"
    match n.kind:
        case "assigned":
            return f"{who} gave you {_things(n, name, 'tasks')}"
        case "mentioned":
            return f"{who} mentioned you on {_short(first.title or 'something')}"
        case "commented":
            return f"{who} commented on {_short(first.title or 'something')}"
        case "status":
            now = f" to {_short(first.status)}" if n.count == 1 and first.status else ""
            return f"{who} changed the status of {_things(n, name, 'tasks')}{now}"
        case "due" if n.what == "moved":
            return f"{who} changed the due date of {_things(n, name, 'tasks')}"
        case "due":
            verb = "is" if n.count == 1 else "are"
            what = f"{_things(n, name[0].upper() + name[1:], 'tasks')} {verb}"
            return f"{what} late" if n.what == "late" else f"{what} due soon"
        case "approval" if n.what == "submitted":
            return f"{who} sent time for your approval"
        case "approval":
            return f"{who} {n.what} your time"
        case "client" if n.what == "asked":
            return f"{who} asks you to approve {_things(n, name, _MANY[n.about])}"
        case "client" if n.what == "waiting":
            return f"{who} is waiting for you: {_things(n, name, 'items')}"
        case "client" if n.what == "approved":
            return f"{who} approved {_things(n, name, _MANY[n.about])}"
        case "client":
            return f"{who} asked for changes to {_things(n, name, _MANY[n.about])}"
        case "budget":
            return f"The budget of {_short(n.project)} has reached {n.what}%"


def _detail(n: NoticeView, s: Subject) -> str | None:
    if n.about == "timesheet":
        return f"Week of {_day(s.week_on)}" if s.week_on else None
    if n.portal or n.kind == "client":
        return _short(s.title) if s.title and n.count > 1 else None
    if n.about != "task" or not s.title:
        return None
    due = f", due {_day(s.due_on)}" if n.kind in ("due", "assigned") and s.due_on else ""
    if n.count == 1 and not due:
        return None
    return f"{n.project_code}-{s.number} {_short(s.title)}{due}"


def link(org_id: UUID, n: NoticeView) -> str:
    base = f"{settings().web_url}/o/{org_id}"
    project = f"{base}/p/{n.project_id}"
    comment = f"comment={n.comment_id}" if n.comment_id else ""
    if n.portal:
        thing = f"{n.about}={n.about_ids[0]}" if n.about != "project" and n.count == 1 else ""
        return f"{base}/portal/{n.project_id}?{'&'.join(x for x in (thing, comment) if x)}"
    if n.kind == "client":
        return f"{project}/client"
    if n.about == "timesheet":
        if n.what == "submitted":
            return f"{base}/approvals"
        week = n.subjects[0].week_on
        return f"{base}/time?week={week}" if week else f"{base}/time"
    if n.kind == "budget":
        return f"{project}/budget"
    if n.about == "project":
        return f"{project}/activity?{comment}"
    if n.count > 1:
        return project
    place = f"/files?file={n.about_ids[0]}" if n.about == "file" else f"?task={n.about_ids[0]}"
    return project + place + (f"&{comment}" if comment else "")


def push(org_id: UUID, n: NoticeView) -> Push:
    """Names and titles, as in the subject of an email. Never what someone wrote."""
    return Push(
        id=n.id, title=_short(n.project), text=" ".join(headline(n).split()),
        path=link(org_id, n).removeprefix(settings().web_url),
    )  # fmt: skip


def push_of_many(org_id: UUID, org: str, found: Sequence[NoticeView]) -> Push:
    return Push(
        id=found[0].id, title=_short(org), text=f"{len(found)} updates",
        path=f"/o/{org_id}/notifications",
    )  # fmt: skip


def mail(to: str, org_id: UUID, org: str, found: Sequence[NoticeView], more: int) -> Mail:
    """`more` is how many are left out."""
    if len(found) == 1 and not more:
        subject = headline(found[0])
    else:
        subject = f"{len(found) + more} updates in {_short(org)}"
    text, html = [], []
    for i, n in enumerate(found):
        details = [d for s in n.subjects[:_MOST_SUBJECTS] if (d := _detail(n, s))]
        if n.count > _MOST_SUBJECTS and details:
            details.append(f"and {n.count - len(details)} more")
        url = link(org_id, n)
        text.append("\n".join([headline(n), *(f"  {d}" for d in details), f"  {url}"]))
        top = "border-top:1px solid #d5dfe9;padding-top:16px;margin-top:16px" if i else "margin:0"
        cls = ' class="hairline"' if i else ""
        sub = (
            '<span class="quiet" style="display:block;color:#515c6c;font-size:14px;margin-top:2px">'
            f"{escape(_short(n.project))}</span>"
        )
        extra = "".join(
            f'<span style="display:block;font-size:14px;margin-top:2px">{escape(d)}</span>'
            for d in details
        )
        html.append(
            f'<p{cls} style="{top}"><a class="lnk" href="{escape(url)}"'
            f' style="color:#1853c6;font-weight:600;text-decoration:none">{escape(headline(n))}</a>'
            f"{sub}{extra}</p>"
        )
    everything = settings().web_url + f"/o/{org_id}/notifications"
    if more:
        text.append(f"And {more} more: {everything}")
        html.append(
            f'<p style="margin:20px 0 0"><a class="lnk" href="{escape(everything)}"'
            f' style="color:#1853c6">And {more} more</a></p>'
        )
    choose = f"{everything}/settings"
    text.append(f"Choose what {_short(org)} sends you: {choose}")
    html.append(
        '<p class="quiet hairline" style="color:#515c6c;font-size:14px;margin:28px 0 0;'
        f'padding-top:16px;border-top:1px solid #d5dfe9"><a class="quiet" href="{escape(choose)}"'
        f' style="color:#515c6c">Choose what {escape(_short(org))} sends you</a></p>'
    )
    return Mail(
        kind="notices", to=to, subject=" ".join(subject.split()), text="\n\n".join(text) + "\n",
        html=letter("".join(html)),
    )  # fmt: skip
