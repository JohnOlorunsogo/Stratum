"""Sends email. What an email says belongs to the module that asked for it."""

import asyncio
import smtplib
from email.message import EmailMessage
from urllib.parse import unquote, urlsplit
from uuid import UUID

from core.identity.public import MAIL_REQUESTED, Mail, find_mail
from core.kit.config import settings
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.logs import log
from core.kit.runtime import Runtime


class Unsendable(Exception):
    """No mail server we use could take this message."""


def send(mail: Mail, message_id: str) -> None:
    s = settings()
    server = urlsplit(s.smtp_url)
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = s.mail_from, mail.to, mail.subject
    # Mail software may read something else than we do in an odd address
    if [a.addr_spec for a in message["To"].addresses] != [mail.to]:
        raise Unsendable
    # The same for every try, so a mail server can drop a second copy
    message["Message-ID"] = f"<{message_id}@{urlsplit(s.web_url).hostname}>"
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(mail.text)
    message.add_alternative(mail.html, subtype="html")
    kind = smtplib.SMTP_SSL if server.scheme == "smtps" else smtplib.SMTP
    with kind(
        server.hostname or "", server.port or (465 if server.scheme == "smtps" else 587), timeout=10
    ) as smtp:
        if s.env in ("staging", "production") and server.scheme != "smtps":
            smtp.starttls()
        if server.username:
            smtp.login(unquote(server.username), unquote(server.password or ""))
        try:
            smtp.send_message(message, to_addrs=[mail.to])
        except (smtplib.SMTPNotSupportedError, ValueError) as e:
            # This message, not the connection. It must not hold up the ones behind it
            raise Unsendable from e


# About one message or address. Anything else means that no mail can be sent now
REFUSED = (
    smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError, Unsendable,
)  # fmt: skip


class TryLater(Exception):
    """The server takes mail, but not to this address now."""


class MailSender(Reader):
    """If the mail server is down, all mail waits here in order. An address it refuses is
    recorded, and one it wants to hear about later is set aside, so neither holds up the rest."""

    name = "notification.mail"
    topics = ("identity.events",)
    module = Module.NOTIFICATION
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != MAIL_REQUESTED.name:
            return
        mail_id = UUID(event.subject)
        mail = await find_mail(self.runtime, mail_id)
        if mail is None:
            return
        result = "sent"
        try:
            await asyncio.to_thread(send, mail, str(mail_id))
        except REFUSED as e:
            if will_pass(e):
                raise TryLater(str(mail_id)) from None
            result = "refused"
            log.warning("email refused", extra={"mail": str(mail_id), "kind": mail.kind})
        await tx.run(
            "INSERT INTO notification.delivery (org_id, mail_id, kind, result)"
            " VALUES (:org, :mail, :kind, :result)",
            org=event.orgid, mail=mail_id, kind=mail.kind, result=result,
        )  # fmt: skip


def will_pass(e: Exception) -> bool:
    """Codes from 400 to 499 mean "later"."""
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        return all(400 <= code < 500 for code, _ in e.recipients.values())
    return isinstance(e, smtplib.SMTPResponseException) and 400 <= e.smtp_code < 500
