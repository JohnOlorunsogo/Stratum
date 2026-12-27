"""Email addresses we write to, and how often."""

import re
import unicodedata
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator

from core.kit.errors import Problem
from core.kit.limits import Rule
from core.kit.runtime import Runtime

MAIL_TO = Rule("mail-to", 5, 3600)
# Stops an organization being used to send unwanted mail
INVITES = Rule("invitations", 500, 24 * 3600)
# The same across all of one person's organizations
INVITES_BY = Rule("invitations-person", 500, 24 * 3600)

# Fewer characters than the standard allows. Mail software reads some of the others, such as
# "=?", as instructions, and then delivers to an address other than the one we see here.
_ATOM = r"[a-z0-9#$&'*+/^_{|}~-]+"
_EMAIL = re.compile(rf"(?=[^@]{{1,64}}@){_ATOM}(\.{_ATOM})*@([a-z0-9-]+\.)+[a-z][a-z0-9-]+")


def an_email(value: str) -> str:
    value = value.lower()
    if len(value) > 254 or not _EMAIL.fullmatch(value):
        raise ValueError("Write an email address such as name@example.com")
    return value


Email = Annotated[str, AfterValidator(an_email)]


async def slow_mail_to(
    run: Runtime, email: str, why: Literal["sign-up", "recover", "invite", "reset"]
) -> None:
    # Apart, so nobody can block someone's recovery by signing them up over and over
    await run.limits.hit(MAIL_TO, f"{why} {email}")


async def count_invitation(run: Runtime, org_id: UUID, user_id: UUID) -> None:
    await run.limits.hit(INVITES, str(org_id))
    await run.limits.hit(INVITES_BY, str(user_id))


_WEB = re.compile(r"://|\bwww\.|\w\.\w+/")


def a_name(value: str) -> str:
    """Names go into emails that we send, so they may not look like part of the message."""
    value = " ".join(value.split())
    hidden = any(unicodedata.category(c)[0] == "C" and c not in "\u200c\u200d" for c in value)
    if not value or hidden or _WEB.search(value.lower()):
        raise Problem(
            422, "name_not_allowed", "A name cannot hold a web address or hidden characters"
        )
    return value
