import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import ClassVar, Self
from uuid import uuid7

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import mails
from core.kit.db import Module
from core.kit.events import Relay
from core.notification import service, words
from core.notification.service import MailSender
from core.notification.showing import NoticeView, Subject
from tests.world import World


async def queued(world: World, relay_engine: AsyncEngine, to: str, **params: str) -> MailSender:
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        await mails.queue(tx, "organization_approved", to, **({"org": "Acme"} | params))
    while await Relay(relay_engine).run_once():
        pass
    sender = MailSender(relay_engine, world.run.db)
    sender.runtime = world.run
    sender.retries = (0.0,)  # type: ignore[misc]
    return sender


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[mails.Mail]:
    box: list[mails.Mail] = []
    monkeypatch.setattr(service, "send", lambda mail, _: box.append(mail))
    return box


async def drain(sender: MailSender) -> None:
    while await sender.run_once():
        pass


async def test_each_mail_is_sent_once(
    world: World, relay_engine: AsyncEngine, sent: list[mails.Mail]
) -> None:
    to = f"{uuid7()}@example.test"
    sender = await queued(world, relay_engine, to)
    await drain(sender)
    await drain(sender)
    assert [m.subject for m in sent if m.to == to] == ["Acme is ready on Stratum"]


async def test_names_cannot_add_headers_or_markup(world: World) -> None:
    mail = mails.render(
        "organization_approved", "a@example.test", {"org": "Acme\r\nBcc: x@y.test <b>hi</b>"}
    )
    assert mail.subject.splitlines() == [mail.subject]
    assert "<b>hi" not in mail.html


async def test_a_name_cannot_carry_a_message(world: World) -> None:
    mail = mails.render(
        "organization_approved", "a@example.test", {"org": "Your password leaked.\n\n" * 9}
    )
    line = next(x for x in mail.text.splitlines() if "checking" in x)
    assert "Your password leaked. Your" in line
    assert len(line) < 130


class Server:
    """Records who a message really goes to."""

    refuses = False
    reached: ClassVar[list[str]] = []

    def __init__(self, *_: object, **__: object) -> None: ...
    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None: ...

    def send_message(self, _: EmailMessage, *, to_addrs: list[str]) -> None:
        if self.refuses:
            raise smtplib.SMTPNotSupportedError
        self.reached.extend(to_addrs)


async def test_mail_goes_only_to_the_address_we_meant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(smtplib, "SMTP", Server)
    monkeypatch.setattr(Server, "reached", [])
    for to in ("=?utf-8?q?evil=40evil.test=2c?=x@firm.test", "a@firm.test, b@evil.test"):
        with pytest.raises(service.Unsendable):
            service.send(mails.render("organization_approved", to, {"org": "Acme"}), "1")
    assert Server.reached == []
    service.send(mails.render("organization_approved", "a@firm.test", {"org": "Acme"}), "1")
    assert Server.reached == ["a@firm.test"]


async def test_an_unsendable_message_does_not_hold_up_the_rest(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smtplib, "SMTP", Server)
    monkeypatch.setattr(Server, "refuses", True)
    sender = await queued(world, relay_engine, f"{uuid7()}@example.test")
    await drain(sender)
    monkeypatch.setattr(Server, "refuses", False)
    to = f"{uuid7()}@example.test"
    await drain(await queued(world, relay_engine, to))
    assert to in Server.reached


async def test_a_bad_address_does_not_hold_up_the_rest(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    never, busy, fine = (f"{n}-{uuid7()}@example.test" for n in ("never", "busy", "fine"))
    answers = {never: 550, busy: 451}
    tried: list[str] = []

    def send(mail: mails.Mail, _: str) -> None:
        tried.append(mail.to)
        if code := answers.get(mail.to):
            raise smtplib.SMTPRecipientsRefused({mail.to: (code, b"")})

    monkeypatch.setattr(service, "send", send)
    for to in (never, busy, fine):
        sender = await queued(world, relay_engine, to)
    await drain(sender)
    assert (tried.count(never), tried.count(fine)) == (1, 1)
    del answers[busy]
    tried.clear()
    await sender.retry()
    await sender.retry()
    assert tried == [busy]


async def test_mail_waits_while_the_server_is_down(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    to = f"{uuid7()}@example.test"
    sender = await queued(world, relay_engine, to)

    def down(*_: object) -> None:
        raise ConnectionRefusedError

    monkeypatch.setattr(service, "send", down)
    with pytest.raises(ConnectionRefusedError):
        await drain(sender)
    box: list[str] = []
    monkeypatch.setattr(service, "send", lambda mail, _: box.append(mail.to))
    await drain(sender)
    assert box.count(to) == 1


def test_mail_html_uses_strata_loads_nothing_and_escapes_names() -> None:
    identity_mail = mails.render(
        "organization_approved",
        "a@example.test",
        {"org": "Acme <b>Studio</b>"},
    )
    notice = NoticeView(
        id=uuid7(),
        kind="commented",
        what="commented",
        about="task",
        about_ids=[uuid7()],
        project_id=uuid7(),
        project="<b>Harbor</b> website",
        project_code="WEB",
        actor_ids=[uuid7()],
        actors=["Ada <b>Lindqvist</b>"],
        count=1,
        subjects=[
            Subject(
                id=uuid7(),
                number=1,
                title="<b>Sitemap</b>",
                status=None,
                due_on=None,
                week_on=None,
            )
        ],
        comment_id=None,
        portal=False,
        last_at=datetime.now(UTC),
        read_at=None,
    )
    notice_mail = words.mail("a@example.test", uuid7(), "Acme <b>Studio</b>", [notice], more=0)
    for m in (identity_mail, notice_mail):
        low = m.html.lower()
        for color in ("#f3b35e", "#5cc9c4", "#b3cfee", "#3f78ea"):
            assert color in low
        assert "Stratum" in m.html
        assert "src=" not in low
        assert "url(" not in low
        assert "@import" not in low
        assert "<b>" not in m.html
        assert "&lt;b&gt;" in m.html
