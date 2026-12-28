"""Emails that identity asks for. The notification module sends them.

`queue` stores what a mail needs in the same transaction as the change. `render` turns it into
words when it is sent, and works out the link then, so no working link is ever stored.
"""

import json
from collections.abc import Callable
from html import escape
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import text

from core.kit import events
from core.kit.config import settings
from core.kit.db import Database, Module, Tx
from core.kit.events import NO_ORG, EventData
from core.kit.keys import keys

MAIL_REQUESTED = events.define("identity.mail.requested", "identity.events", EventData)

Kind = Literal[
    "sign_up",
    "already_registered",
    "recover",
    "account_reset",
    "first_way_in",
    "sso_changed",
    "invitation",
    "guest_invitation",
    "guest_added",
    "new_device",
    "wrong_codes",
    "refresh_reused",
    "api_key_created",
    "methods_changed",
    "organization_approved",
    "join_approved",
    "domain_failing",
    "trial_ending",
    "trial_over",
    "plan_ending",
    "plan_over",
    "payment_failed",
    "export_asked",
    "support_asked",
    "support_allowed",
    "organization_suspended",
    "organization_reopened",
    "organization_closing",
    "organization_closing_soon",
    "organization_kept",
    "organization_deleted",
    "account_deleted",
    "export_ready",
    "export_failed",
]


class Mail(BaseModel):
    kind: str
    to: str
    subject: str
    text: str
    html: str


async def queue(tx: Tx, kind: Kind, to: str, *, outlives: bool = False, **params: str) -> None:
    """`outlives`: it must arrive although everything of the organization is being deleted."""
    mail_id = uuid7()
    await tx.conn.execute(
        text(
            "INSERT INTO identity.mail (id, kind, recipient, params)"
            " VALUES (:id, :kind, :to, CAST(:params AS jsonb))"
        ),
        {"id": mail_id, "kind": kind, "to": to, "params": json.dumps(params)},
    )
    where = None if outlives else tx.org_id
    async with tx.within(where):
        await events.emit(
            tx, MAIL_REQUESTED, subject=mail_id, key=where or NO_ORG, data=EventData(version=1)
        )


async def to_owners(tx: Tx, kind: Kind, *, outlives: bool = False, **params: str) -> None:
    for r in await tx.all(
        "SELECT u.email, o.name FROM identity.membership m"
        " JOIN identity.user_account u ON u.id = m.user_id"
        " JOIN identity.organization o ON o.id = m.org_id"
        " WHERE m.org_id = :org AND m.ended_at IS NULL AND m.role = 'owner'",
        org=tx.org_id,
    ):
        await queue(
            tx, kind, r.email, outlives=outlives, org=r.name, org_id=str(tx.org_id), **params
        )


async def find(db: Database, mail_id: UUID) -> Mail | None:
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        row = await tx.one(
            "SELECT kind, recipient, params FROM identity.mail WHERE id = :id", id=mail_id
        )
    return render(row.kind, row.recipient, row.params) if row else None


def link(path: str, purpose: str, *ids: UUID) -> str:
    # After the #, so the token stays out of server logs and is not passed on to other sites
    return f"{settings().web_url}{path}#{keys().link(purpose, *ids)}"


Words = tuple[str, list[str], tuple[str, str] | None]
SECURITY = "/account"


def _not_you(p: dict[str, Any]) -> str:
    return "If this was not you, end that session and change how you sign in."


_KEPT = (
    "After that everything stays there to read and export, and nothing can be changed until there"
    " is a plan again. Nothing is deleted."
)


_NOW = (
    "Everything is still there to read and export, and can be changed again as soon as there is a"
    " plan. Nothing was deleted."
)


def _plan(p: dict[str, Any]) -> str:
    return f"{settings().web_url}/o/{p['org_id']}/plan"


_WORDS: dict[Kind, Callable[[dict[str, Any]], Words]] = {
    "sign_up": lambda p: (
        "Finish creating your Stratum account",
        ["Confirm this email address to finish creating your account.",
         "The link works once, for 24 hours. If you did not ask for it, ignore this email."],
        ("Confirm email", link("/start", "flow/enrol", UUID(p["flow"]))),
    ),
    "already_registered": lambda p: (
        "You already have a Stratum account",
        ["Someone, probably you, tried to create an account with this email address.",
         "You already have one, so you can sign in. If you did not ask, ignore this email."],
        ("Sign in", f"{settings().web_url}/sign-in"),
    ),
    "recover": lambda p: (
        "Get back into your Stratum account",
        ["Use this link to set up a new way to sign in. You also need a code from your"
         " authenticator app, or one of your recovery codes.",
         "The link works once, for 1 hour. If you did not ask for it, ignore this email."],
        ("Continue", link("/recover", "flow/recover", UUID(p["flow"]))),
    ),
    "first_way_in": lambda p: (
        "Set up your own way into Stratum",
        ["You reach Stratum through your organization so far. Use this link to add a way of your"
         " own to sign in.",
         "The link works once, for 1 hour. If you did not ask for it, ignore this email."],
        ("Set up sign-in", link("/start", "flow/enrol", UUID(p["flow"]))),
    ),
    "sso_changed": lambda p: (
        f"Single sign-on of {p['org']} was changed",
        [f"{p['by']} did this for {p['org']} on Stratum: {p['what']}.",
         "Whoever runs the connected system decides who gets in. If you did not expect this,"
         " open the settings now."],
        ("Open settings", f"{settings().web_url}/o/{p['org_id']}/settings"),
    ),
    "account_reset": lambda p: (
        "Set up your Stratum sign-in again",
        [f"An administrator of {p['org']} started a reset of your sign-in.",
         "Continuing removes every way you sign in today and ends all your sessions. Then you"
         " set up a new one.",
         "The link works once, for 24 hours. If you did not ask for a reset, do not use it, and"
         " tell your administrator."],
        ("Set up sign-in", link("/start", "flow/enrol", UUID(p["flow"]))),
    ),
    "invitation": lambda p: (
        f"{p['by']} invited you to {p['org']} on Stratum",
        [f"{p['by']} invited you to join {p['org']}.",
         "The invitation is for this email address and works for 7 days."],
        ("Join", link("/invitation", "invitation", UUID(p["org_id"]), UUID(p["invitation"]))),
    ),
    "guest_invitation": lambda p: (
        f"{p['by']} at {p['org']} invited you to a project",
        [f"{p['by']} invited you to follow a project that {p['org']} runs for you on Stratum. You"
         " can see its progress, open shared files and approve work there. It is free for you.",
         "The invitation is for this email address and works for 7 days."],
        ("Open the project",
         link("/invitation", "invitation", UUID(p["org_id"]), UUID(p["invitation"]))),
    ),
    "guest_added": lambda p: (
        f"{p['by']} at {p['org']} opened another project for you",
        [f"{p['by']} added you to another project that {p['org']} runs for you on Stratum."],
        ("Open the project", f"{settings().web_url}/o/{p['org_id']}/portal/{p['project_id']}"),
    ),
    "new_device": lambda p: (
        "New sign-in to your Stratum account",
        [f"Your account was used to sign in on a new device: {p['device']}, at {p['at']} UTC.",
         _not_you(p)],
        ("Check your sessions", settings().web_url + SECURITY),
    ),
    "api_key_created": lambda p: (
        "New API key on your Stratum account",
        [f"An API key was made with your account on {p['device']}, at {p['at']} UTC. A program that"
         " has it can work with your projects as you.",
         _not_you(p)],
        ("Check your sessions", settings().web_url + SECURITY),
    ),
    "refresh_reused": lambda p: (
        "We ended a session on your Stratum account",
        [f"The session on {p['device']} was used from two places at once. That can mean someone"
         " copied it, so we ended it.",
         "Sign in again to continue. If you see sessions you do not know, end them."],
        ("Check your sessions", settings().web_url + SECURITY),
    ),
    "wrong_codes": lambda p: (
        "Someone is trying codes on your Stratum account",
        [f"Several wrong codes were typed for your account, the last on {p['device']} at"
         f" {p['at']} UTC. Whoever did it already got past the first step, such as your password.",
         "If this was not you, change your password now."],
        ("Change how you sign in", settings().web_url + SECURITY),
    ),
    "methods_changed": lambda p: (
        f"{p['what']} on your Stratum account",
        [f"{p['what']} on your account at {p['at']} UTC, from {p['device']}.", _not_you(p)],
        ("Check your sign-in methods", settings().web_url + SECURITY),
    ),
    "organization_approved": lambda p: (
        f"{p['org']} is ready on Stratum",
        [f"We finished checking {p['org']}. You can start using it now."],
        ("Open Stratum", settings().web_url),
    ),
    "join_approved": lambda p: (
        f"You can now open {p['org']} on Stratum",
        [f"An administrator approved your request to join {p['org']}."],
        ("Open Stratum", settings().web_url),
    ),
    "domain_failing": lambda p: (
        f"We can no longer confirm that {p['org']} owns {p['domain']}",
        [f"The DNS record that proves {p['org']} owns {p['domain']} is missing.",
         "Put it back within 7 days. After that, people with this domain can no longer join by"
         " themselves. Nobody loses access."],
        ("Open domain settings", settings().web_url),
    ),
    "export_asked": lambda p: (
        f"{p['by']} is exporting everything in {p['org']}",
        [f"{p['by']} asked for an export of everything that {p['org']} has on Stratum, with all"
         " files and all private projects.",
         "Owners and administrators can fetch it for 7 days. If you did not expect this, open the"
         " settings to remove it."],
        ("Open settings", f"{settings().web_url}/o/{p['org_id']}/settings"),
    ),
    "support_asked": lambda p: (
        f"Stratum support asks to look into {p['org']}",
        [f"To help you, we would like to look at what is in {p['org']}: {p['why']}",
         "We cannot see it unless you allow it, for as long as you choose, at most 24 hours. You"
         " can end it at any moment, and your audit log shows each time we looked."],
        ("Open settings", f"{settings().web_url}/o/{p['org_id']}/settings"),
    ),
    "support_allowed": lambda p: (
        f"Stratum support may look into {p['org']}",
        [f"{p['by']} allowed Stratum support to look at what is in {p['org']}, for"
         f" {p['hours']} {'hour' if p['hours'] == '1' else 'hours'}. We can read, and change"
         " nothing.",
         "Your audit log shows each time we looked. If you did not expect this, end it in the"
         " settings."],
        ("Open settings", f"{settings().web_url}/o/{p['org_id']}/settings"),
    ),
    "organization_suspended": lambda p: (
        f"{p['org']} is closed for now",
        [f"We closed {p['org']} on Stratum. Nobody can open it, and nothing was deleted.",
         p["why"],
         f"Write to {settings().support_email} to have it opened again."],
        None,
    ),
    "organization_reopened": lambda p: (
        f"{p['org']} is open again",
        [f"Everyone can open {p['org']} on Stratum again. Everything is as it was."],
        ("Open Stratum", f"{settings().web_url}/o/{p['org_id']}"),
    ),
    "organization_closing": lambda p: (
        f"{p['org']} is closed, and deleted on {p['day']}",
        [f"{p['by']} closed {p['org']} on Stratum. Nobody can work in it any more.",
         f"On {p['day']} everything in it is deleted: projects, tasks, files, hours and"
         " settings. Until then any owner can take it back, or still export everything.",
         "If you did not expect this, take it back now."],
        ("Open it", f"{settings().web_url}/o/{p['org_id']}"),
    ),
    "organization_closing_soon": lambda p: (
        f"{p['org']} is deleted on {p['day']}",
        [f"{p['org']} on Stratum was closed by an owner. On {p['day']} everything in it is"
         " deleted, and nobody can bring it back after that.",
         "Until then any owner can take it back, or export everything."],
        ("Open it", f"{settings().web_url}/o/{p['org_id']}"),
    ),
    "organization_kept": lambda p: (
        f"{p['org']} is open again",
        [f"An owner took back the closing of {p['org']} on Stratum. Everything is as it was.",
         "If it had a subscription, that is still cancelled. You can keep it under Plan."],
        ("Open the plan", _plan(p)),
    ),
    "account_deleted": lambda _: (
        "Your Stratum account was deleted",
        ["Your account on Stratum is gone, with your name, your ways to sign in and your settings."
         " What you did for an organization stays there, under \"Former member\".",
         "Backups forget you within 35 days. If you did not do this, write to us at once."],
        None,
    ),
    "organization_deleted": lambda p: (
        f"{p['org']} was deleted",
        [f"Everything in {p['org']} on Stratum was deleted: projects, tasks, files, hours and"
         " settings. It is gone from our backups within 35 days.",
         "The log of who did what stays for as long as our terms say. Your own account stays"
         " too."],
        None,
    ),
    "export_ready": lambda p: (
        f"The export of {p['org']} is ready",
        [f"Everything that {p['org']} has on Stratum is ready to download, for the next 7 days.",
         "Keep it safe. It has all files and all private projects."],
        ("Fetch it", f"{settings().web_url}/o/{p['org_id']}/settings"),
    ),
    "export_failed": lambda p: (
        f"The export of {p['org']} could not be made",
        [f"We tried several times to export everything that {p['org']} has on Stratum, and it did"
         " not work. We have been told as well. You can ask for a new one at any time."],
        ("Open settings", f"{settings().web_url}/o/{p['org_id']}/settings"),
    ),
    "trial_ending": lambda p: (
        f"The trial of {p['org']} ends on {p['day']}",
        [f"The trial of {p['org']} on Stratum ends on {p['day']}. Choose a plan to go on working"
         " there.", _KEPT],
        ("Choose a plan", _plan(p)),
    ),
    "trial_over": lambda p: (
        f"The trial of {p['org']} is over",
        [f"The trial of {p['org']} on Stratum is over. {_NOW}"],
        ("Choose a plan", _plan(p)),
    ),
    "plan_ending": lambda p: (
        f"The subscription of {p['org']} ends on {p['day']}",
        [f"The Stratum subscription of {p['org']} ends on {p['day']}.", _KEPT],
        ("Open the plan", _plan(p)),
    ),
    "plan_over": lambda p: (
        f"The subscription of {p['org']} has ended",
        [f"The Stratum subscription of {p['org']} has ended. {_NOW}"],
        ("Choose a plan", _plan(p)),
    ),
    "payment_failed": lambda p: (
        f"The payment for {p['org']} did not go through",
        [f"We could not collect the payment for {p['org']} on Stratum. Often a card has expired.",
         f"Everything goes on working until {p['day']}. Please put it right before then."],
        ("Open the plan", _plan(p)),
    ),
}  # fmt: skip


def _short(name: str) -> str:
    name = " ".join(name.split())
    return name if len(name) <= 60 else f"{name[:59]}…"


def button(label: str, url: str) -> str:
    return (
        '<p style="margin:24px 0 0"><a class="btn" href="'
        f'{escape(url)}" style="display:inline-block;padding:12px 20px;border-radius:10px;'
        'background:#1853c6;color:#ffffff;font-weight:600;text-decoration:none">'
        f"{escape(label)}</a></p>"
    )


def render(kind: Kind, to: str, params: dict[str, Any]) -> Mail:
    # Names are chosen by whoever sends the mail. Kept short, so they cannot carry a message
    names = {k: _short(params[k]) for k in ("org", "by") if k in params}
    subject, lines, action = _WORDS[kind](params | names)
    subject = " ".join(subject.split())  # A line break here could add headers
    body = "\n\n".join(lines)
    html = "".join(f'<p style="margin:0 0 16px">{escape(line)}</p>' for line in lines)
    if action:
        label, url = action
        body += f"\n\n{label}: {url}"
        html += button(label, url)
    return Mail(kind=kind, to=to, subject=subject, text=body + "\n", html=letter(html))


_STRATA = (
    '<table role="presentation" aria-hidden="true" cellpadding="0" cellspacing="0" border="0"'
    ' style="margin:0 0 24px"><tr>'
    '<td style="vertical-align:middle;padding-right:12px">'
    '<table role="presentation" cellpadding="0" cellspacing="0" border="0">'
    '<tr><td width="40" height="5" bgcolor="#f3b35e"'
    ' style="font-size:0;line-height:0">&nbsp;</td></tr>'
    '<tr><td height="2" style="font-size:0;line-height:0">&nbsp;</td></tr>'
    '<tr><td width="40" height="5" bgcolor="#5cc9c4"'
    ' style="font-size:0;line-height:0">&nbsp;</td></tr>'
    '<tr><td height="2" style="font-size:0;line-height:0">&nbsp;</td></tr>'
    '<tr><td width="40" height="5" bgcolor="#b3cfee"'
    ' style="font-size:0;line-height:0">&nbsp;</td></tr>'
    '<tr><td height="2" style="font-size:0;line-height:0">&nbsp;</td></tr>'
    '<tr><td width="40" height="5" bgcolor="#3f78ea"'
    ' style="font-size:0;line-height:0">&nbsp;</td></tr>'
    "</table></td>"
    '<td class="ink" style="vertical-align:middle;font-size:18px;font-weight:700;'
    'letter-spacing:-0.01em;color:#161f30">Stratum</td>'
    "</tr></table>"
)

_MAIL_STYLE = (
    "<style>"
    "@media (prefers-color-scheme:dark){"
    ".ground{background-color:#0a0f19!important}"
    ".card{background-color:#151b25!important;border-color:#2a3444!important}"
    ".ink,.card{color:#eef2f7!important}"
    ".quiet{color:#a2acb9!important}"
    ".lnk{color:#84b7f9!important}"
    ".btn{background-color:#84b7f9!important;color:#060f21!important}"
    ".hairline{border-color:#2a3444!important}"
    "}"
    "</style>"
)


def letter(html: str) -> str:
    """The look of every mail, around what it says."""
    font = "-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif"
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        f"{_MAIL_STYLE}</head>"
        f'<body class="ground" bgcolor="#e9f1f8" style="margin:0;padding:24px 16px;'
        f'background:#e9f1f8;font:16px/1.55 {font};color:#161f30">'
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%"'
        ' class="ground" bgcolor="#e9f1f8" style="background:#e9f1f8">'
        '<tr><td align="center">'
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%"'
        ' style="max-width:560px"><tr>'
        f'<td class="card" bgcolor="#ffffff" style="background:#ffffff;border:1px solid #d5dfe9;'
        f'border-radius:18px;padding:32px;font:16px/1.55 {font};color:#161f30;text-align:left">'
        f"{_STRATA}{html}"
        "</td></tr></table></td></tr></table></body></html>"
    )
