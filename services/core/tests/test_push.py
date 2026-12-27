"""Pushes to phones: to whom, when, what they say, and what happens when one cannot be sent."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.config import settings
from core.kit.db import Database, Module
from core.notification import jobs
from core.notification.push import Pusher
from tests.test_comments import say
from tests.test_notices import prefer, read, told
from tests.test_phones import phone
from tests.test_work import new_task
from tests.world import Org, Person, World, said


def pem(key: Any) -> str:
    return key.private_bytes(  # type: ignore[no-any-return]
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()  # fmt: skip


APPLE, GOOGLE = ec.generate_private_key(ec.SECP256R1()), rsa.generate_private_key(65537, 2048)


RUN = uuid7().hex


class Phones:
    """Apple and Google, as far as we talk to them."""

    def __init__(self) -> None:
        self.got: list[dict[str, Any]] = []
        self.answers: list[httpx.Response] = []
        self.tokens_given = 0

    def __call__(self, r: httpx.Request) -> httpx.Response:
        if r.url.host == "oauth2.test":
            self.tokens_given += 1
            return httpx.Response(200, json={"access_token": "for-google", "expires_in": 3600})
        self.got.append({"url": str(r.url), "headers": r.headers, "body": json.loads(r.content)})
        return self.answers.pop(0) if self.answers else httpx.Response(200, json={})

    def said(self) -> list[str]:
        return [
            g["body"]["aps"]["alert"]["body"] if "aps" in g["body"]
            else g["body"]["message"]["notification"]["body"]
            for g in self.got
        ]  # fmt: skip


@pytest.fixture
def phones() -> Phones:
    return Phones()


@pytest.fixture
async def pushed(world: World, relay_engine: AsyncEngine, phones: Phones) -> AsyncIterator[Any]:
    s = settings().model_copy(
        update={
            "apns_key": pem(APPLE), "apns_key_id": "KEY", "apns_team_id": "TEAM",
            "fcm_account": json.dumps({
                "client_email": "push@test", "token_uri": "https://oauth2.test/token",
                "private_key": pem(GOOGLE), "project_id": "stratum",
            }),
        }
    )  # fmt: skip
    pusher = Pusher(s, httpx.MockTransport(phones))

    async def run() -> list[str]:
        phones.got.clear()
        while await jobs.send_pushes(relay_engine, world.run, pusher):
            pass
        return phones.said()

    yield run
    await pusher.close()


async def ready(db: Database, org: Org, ago: timedelta = timedelta(minutes=2)) -> None:
    async with db.transaction(Module.NOTIFICATION, org_id=org.id) as tx:
        await tx.run("UPDATE notification.notice SET push_at = push_at - :ago", ago=ago)


async def carries(
    world: World, who: Person, token: str = "a1" * 32, platform: str = "ios", **more: Any
) -> httpx.AsyncClient:
    http, _ = await phone(world, who)
    r = await http.put(
        "/v1/me/push-address", json={"platform": platform, "token": token} | more
    )  # fmt: skip
    assert r.status_code == 204, r.text
    return http


def fresh(n: int) -> str:
    """An iPhone no other test knows."""
    return f"{RUN}{n:04}".rjust(64, "0")


async def test_an_iphone_hears_of_a_task(
    world: World, db: Database, follow: Any, pushed: Any, phones: Phones
) -> None:
    org = await world.org("Studio")
    ann = await world.join(org, project_role="contributor")
    await carries(world, ann, fresh(1), sandbox=True)
    task = await new_task(org, org.owner, title="Measure the site", owner_id=str(ann.id))
    await follow()
    async with db.transaction(Module.NOTIFICATION, org_id=org.id) as tx:
        [wait] = await tx.all("SELECT push_at - first_at AS secs FROM notification.notice")
        assert wait.secs == timedelta(seconds=10)
        # Longer than any machine takes to get here
        await tx.run("UPDATE notification.notice SET push_at = push_at + interval '1 hour'")
    assert await pushed() == []
    await ready(db, org, timedelta(hours=1, minutes=2))
    [text] = await pushed()
    assert text.endswith("gave you “Measure the site”")
    [got] = phones.got
    assert got["url"] == f"https://api.sandbox.push.apple.com/3/device/{fresh(1)}"
    assert got["body"]["path"] == f"/o/{org.id}/p/{org.project['id']}?task={task['id']}"
    kind, token = got["headers"]["authorization"].split(" ")
    said_who = jwt.decode(token, APPLE.public_key(), ["ES256"])
    assert (kind, said_who["iss"]) == ("bearer", "TEAM")
    assert jwt.get_unverified_header(token)["kid"] == "KEY"
    # Once
    await ready(db, org)
    assert await pushed() == []


async def test_an_android_phone_hears_of_it_too(
    world: World, db: Database, follow: Any, pushed: Any, phones: Phones
) -> None:
    org = await world.org("Droid")
    ann = await world.join(org, project_role="contributor")
    await carries(world, ann, f"droid:APA91b-{ann.id}_x", "android")
    task = await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await say(org, org.owner, said("Secret words for ", ann), task_id=task["id"])
    await follow()
    await ready(db, org)
    texts = await pushed()
    assert len(texts) == 2
    assert "Secret" not in json.dumps([g["body"] for g in phones.got])
    assert phones.got[0]["headers"]["authorization"] == "Bearer for-google"
    assert phones.got[0]["url"].endswith("/v1/projects/stratum/messages:send")
    assert phones.tokens_given == 1


async def test_what_was_read_is_not_pushed(
    world: World, db: Database, follow: Any, pushed: Any
) -> None:
    org = await world.org("Read")
    ann = await world.join(org, project_role="contributor")
    await carries(world, ann, fresh(2))
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    await read(org, ann, ids=[n["id"] for n in await told(org, ann)])
    await ready(db, org)
    assert await pushed() == []


async def test_many_at_once_become_one(
    world: World, db: Database, follow: Any, pushed: Any
) -> None:
    org = await world.org("Many")
    ann = await world.join(org, project_role="contributor")
    await carries(world, ann, fresh(3))
    for n in range(4):
        task = await new_task(org, org.owner, title=f"Task {n}")
        await say(org, org.owner, said("For ", ann), task_id=task["id"])
    await follow()
    await ready(db, org)
    assert await pushed() == ["4 updates"]


async def test_quiet_hours_and_choices_hold_a_push_back(
    world: World, db: Database, follow: Any, pushed: Any
) -> None:
    org = await world.org("Quiet")
    ann, bob = [await world.join(org, project_role="contributor") for _ in range(2)]
    await carries(world, ann, fresh(4))
    await carries(world, bob, fresh(5))
    now = datetime.now(UTC)
    await prefer(
        org, ann, quiet_from=(now - timedelta(hours=1)).strftime("%H:%M"),
        quiet_to=(now + timedelta(hours=2)).strftime("%H:%M"),
    )  # fmt: skip
    off = {"app": True, "email": True, "push": False}
    changed = await prefer(org, bob, kinds={"assigned": off})
    assert changed["kinds"]["assigned"] == off
    # A screen that does not know of phones leaves them as they are
    older = await prefer(org, bob, kinds={"assigned": {"app": True, "email": False}})
    assert older["kinds"]["assigned"] == off | {"email": False}
    for who in (ann, bob):
        await new_task(org, org.owner, title="One", owner_id=str(who.id))
    await follow()
    await ready(db, org)
    assert await pushed() == []
    await ready(db, org, timedelta(hours=3))
    assert len(await pushed()) == 1


async def test_a_push_ends_with_the_session_and_the_membership(
    world: World, db: Database, follow: Any, pushed: Any
) -> None:
    org = await world.org("Ends")
    ann, bob, cat = [await world.join(org, project_role="contributor") for _ in range(3)]
    https = [await carries(world, w, fresh(6 + n)) for n, w in enumerate((ann, bob, cat))]
    for who in (ann, bob, cat):
        await new_task(org, org.owner, title="One", owner_id=str(who.id))
    await follow()
    assert (await https[0].post("/v1/auth/sign-out")).status_code == 204
    assert (await https[1].delete("/v1/me/push-address")).status_code == 204
    # A rule the session on that phone does not meet: it could not open what it would show
    async with db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.organization SET max_session_secs = 3600 WHERE id = :id", id=org.id
        )
        await tx.run(
            "UPDATE identity.session SET confirmed_at = now() - interval '2 hours'"
            " WHERE user_id = :id", id=cat.id,
        )  # fmt: skip
    await ready(db, org)
    assert await pushed() == []


async def test_a_phone_belongs_to_whoever_signed_in_last(
    world: World, db: Database, follow: Any, pushed: Any
) -> None:
    org = await world.org("Shared")
    ann, bob = [await world.join(org, project_role="contributor") for _ in range(2)]
    await carries(world, ann, fresh(9))
    await carries(world, bob, fresh(9))
    await new_task(org, org.owner, title="For Ann only", owner_id=str(ann.id))
    await follow()
    await ready(db, org)
    assert await pushed() == []


async def test_a_phone_without_the_app_is_forgotten_and_a_failure_tried_again(
    world: World, db: Database, follow: Any, pushed: Any, phones: Phones
) -> None:
    org = await world.org("Gone")
    ann = await world.join(org, project_role="contributor")
    await carries(world, ann, fresh(10))
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    await ready(db, org)
    phones.answers = [httpx.Response(503, json={"reason": "ServiceUnavailable"})]
    assert len(await pushed()) == 1
    await ready(db, org)
    phones.answers = [httpx.Response(410, json={"reason": "Unregistered"})]
    assert len(await pushed()) == 1
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        kept = await tx.value(
            "SELECT count(*) FROM identity.push_address WHERE user_id = :id", id=ann.id
        )
    assert kept == 0
    await ready(db, org)
    assert await pushed() == []


async def test_only_the_phone_that_failed_is_told_again(
    world: World, db: Database, follow: Any, pushed: Any, phones: Phones
) -> None:
    org = await world.org("Two phones")
    ann = await world.join(org, project_role="contributor")
    await carries(world, ann, fresh(11))
    await carries(world, ann, fresh(12))
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    await ready(db, org)
    phones.answers = [httpx.Response(200, json={}), httpx.Response(503, json={})]
    assert len(await pushed()) == 2
    told_first = phones.got[0]["url"]
    await ready(db, org)
    assert len(await pushed()) == 1
    assert phones.got[0]["url"] != told_first
    await ready(db, org)
    assert await pushed() == []


async def test_an_address_google_does_not_know_is_forgotten(
    world: World, db: Database, follow: Any, pushed: Any, phones: Phones
) -> None:
    org = await world.org("Nonsense")
    ann = await world.join(org, project_role="contributor")
    await carries(world, ann, f"wrong:{ann.id}_x", "android")
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    await ready(db, org)
    why = {"error": {"status": "INVALID_ARGUMENT", "message": "The registration token is not a"
                     " valid FCM registration token"}}  # fmt: skip
    phones.answers = [httpx.Response(400, json=why)]
    assert len(await pushed()) == 1
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        assert not await tx.value(
            "SELECT count(*) FROM identity.push_address WHERE user_id = :id", id=ann.id
        )


@pytest.mark.parametrize(
    "body",
    [
        {"platform": "ios", "token": "../../3/device/abcdefabcdef"},
        {"platform": "ios", "token": "short"},
        {"platform": "android", "token": "x" * 30 + "/../y"},
        {"platform": "windows", "token": "a1" * 32},
    ],
)
async def test_nonsense_is_no_address(world: World, body: dict[str, str]) -> None:
    http, _ = await phone(world, await world.person())
    assert (await http.put("/v1/me/push-address", json=body)).status_code == 422
