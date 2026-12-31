"""Two organizations that must never see each other, built through the real API."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import httpx
from fastapi import FastAPI
from sqlalchemy import Engine, NullPool, create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine

from core.file.scan import scan_next
from core.identity import accounts, mails, organizations, passwords, sessions, totp
from core.identity.accounts import New
from core.identity.sessions import Method, OrgRole
from core.kit.config import settings
from core.kit.db import Module, Tx
from core.kit.events import Relay
from core.kit.keys import keys
from core.kit.runtime import Runtime
from core.platform import support
from core.work import members

PASSWORD = "violet kettle marches past nine"
SECRET = b"twenty bytes exactly"


def direct(url: str) -> Engine:
    """For a moment as another role. It keeps no connection open: a pool that nobody closes holds
    one until Python cleans up, and enough of those leave the server without room."""
    return create_engine(url, poolclass=NullPool)


@dataclass
class Person:
    id: UUID
    email: str
    http: httpx.AsyncClient

    @property
    def session_id(self) -> UUID:
        read = keys().read_access_token(self.http.cookies["access"])
        assert read
        return read[1]


@dataclass
class Org:
    id: UUID
    owner: Person
    project: dict[str, Any] = field(default_factory=dict)
    task: dict[str, Any] = field(default_factory=dict)
    member: Person = field(init=False)
    invitation: UUID = field(init=False)
    domain: UUID = field(init=False)
    request: UUID = field(init=False)
    team: dict[str, Any] = field(init=False)
    client: dict[str, Any] = field(init=False)
    label: dict[str, Any] = field(init=False)
    extra: dict[str, Any] = field(init=False)
    view: dict[str, Any] = field(init=False)
    calendar: dict[str, Any] = field(init=False)
    template: dict[str, Any] = field(init=False)
    away: dict[str, Any] = field(init=False)
    # Time the owner logged, open and submitted
    time: dict[str, Any] = field(init=False)
    sheet: dict[str, Any] = field(init=False)
    # Only after `World.throw_away`
    trashed: dict[str, Any] = field(init=False)
    deleted: dict[str, Any] = field(init=False)
    bulk: dict[str, Any] = field(init=False)
    # The first task waits for this one
    before: dict[str, Any] = field(init=False)
    # A task that repeats
    series: dict[str, Any] = field(init=False)
    # How the project is paid for, and what it was billed
    job_role: dict[str, Any] = field(init=False)
    card: dict[str, Any] = field(init=False)
    expense: dict[str, Any] = field(init=False)
    export: dict[str, Any] = field(init=False)
    # What the owner said about the task
    comment: dict[str, Any] = field(init=False)
    # Checked and ready, and one of which nothing has arrived yet
    file: dict[str, Any] = field(init=False)
    upload: dict[str, Any] = field(init=False)
    # Of the owner
    key_id: UUID = field(init=False)
    connection: UUID = field(init=False)
    ai_run: UUID = field(init=False)
    ai_proposal: UUID = field(init=False)
    whole: UUID = field(init=False)
    # Invited to the project, and not here yet
    guest: dict[str, Any] = field(init=False)
    # Of a milestone, still open
    approval: dict[str, Any] = field(init=False)
    # A comment and a file that clients see
    asked: dict[str, Any] = field(init=False)
    shown: dict[str, Any] = field(init=False)
    # On the project as a viewer. `member` is only in the organization
    viewer: Person = field(init=False)

    @property
    def path(self) -> str:
        return f"/v1/orgs/{self.id}"


def as_template(org: Org) -> dict[str, Any]:
    """The project, with a name for the only role in it."""
    roles = [{"key": f"user:{org.owner.id}", "name": "Lead"}]
    return {"project_id": org.project["id"], "roles": roles}


def said(*parts: str | Person | dict[str, Any]) -> dict[str, Any]:
    """A comment of one line. A person in it is named."""
    line = [
        {"type": "text", "text": p}
        if isinstance(p, str)
        else {"type": "mention", "attrs": {"kind": "user", "id": str(p.id)}}
        if isinstance(p, Person)
        else {"type": "mention", "attrs": {"kind": "team", "id": p["id"]}}
        for p in parts
    ]
    return {"type": "doc", "content": [{"type": "paragraph", "content": line}]}


class World:
    def __init__(self, app: FastAPI) -> None:
        self.app = app
        self.run: Runtime = app.state.runtime
        self.a: Org
        self.b: Org

    def browser(self) -> httpx.AsyncClient:
        """A new browser, at an address of its own so tests do not share attempt limits."""
        raw = uuid7().bytes[-3:]
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=self.app,
                raise_app_exceptions=False,
                client=(f"10.{raw[0]}.{raw[1]}.{raw[2]}", 1),
            ),
            base_url="http://core.test",
        )

    async def account(
        self, name: str = "Pat", domain: str = "example.test", email: str = ""
    ) -> tuple[UUID, str]:
        """Someone with a password and an authenticator app."""
        email = email or f"{name.lower()}-{uuid7()}@{domain}"
        async with self.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
            user_id = await accounts.create(tx, email=email, name=name)
            for new in (
                New("password", secret_hash=await self._password()),
                New("totp", totp_secret=SECRET),
            ):
                await accounts.add_method(tx, user_id, new)
        return user_id, email

    async def _password(self) -> str:
        # Hashing is slow on purpose, so everyone shares one
        self._hash = getattr(self, "_hash", None) or await passwords.make(PASSWORD)
        return self._hash

    async def signed_in(
        self, user_id: UUID, email: str, methods: tuple[Method, ...] = ("password", "totp")
    ) -> Person:
        """A session made directly. The sign-in tests go through the API instead."""
        async with self.run.db.transaction(Module.IDENTITY, org_id=None, user_id=user_id) as tx:
            tokens = await sessions.start(
                tx, user_id, list(methods), strong=len(methods) > 1, device=None
            )
        http = self.browser()
        http.cookies.set("access", tokens.access, domain="core.test")
        http.cookies.set("refresh", tokens.refresh, domain="core.test", path="/v1/auth/refresh")
        return Person(user_id, email, http)

    async def person(self, name: str = "Pat", domain: str = "example.test") -> Person:
        return await self.signed_in(*await self.account(name, domain))

    async def add(self, org: Org, person: Person, role: OrgRole = "member") -> None:
        async with self.run.db.transaction(
            Module.IDENTITY, org_id=org.id, user_id=org.owner.id
        ) as tx:
            await organizations.add_member(tx, self.run.authz, person.id, role, [])

    async def send(self, upload: dict[str, Any], content: bytes) -> None:
        """The missing parts, as a browser would: straight to the storage."""
        async with httpx.AsyncClient() as http:
            for part in upload["links"]:
                at = (part["number"] - 1) * upload["part_size"]
                r = await http.put(part["url"], content=content[at : at + part["size"]])
                assert r.status_code == 200, r.text

    async def file(
        self, org: Org, who: Person, name: str, content: bytes, **where: Any
    ) -> dict[str, Any]:
        """Uploaded, but not checked yet."""
        if "file_id" not in where:
            where = {"project_id": org.project["id"]} | where
        r = await who.http.post(
            f"{org.path}/uploads", json=where | {"name": name, "size": len(content)}
        )
        assert r.status_code == 201, r.text
        await self.send(r.json(), content)
        r = await who.http.post(f"{org.path}/uploads/{r.json()['id']}/complete")
        assert r.status_code == 200, r.text
        made: dict[str, Any] = r.json()
        return made

    async def scanned(self) -> None:
        """As Background would, until nothing waits."""
        relay = create_async_engine(settings().relay_database_url)
        while await scan_next(relay, self.run):
            pass
        await relay.dispose()

    async def org(self, name: str) -> Org:
        owner = await self.person(f"{name}-owner")
        made = await organizations.create(
            self.run.db, self.run.authz, name=name, owner=owner.id, check=False
        )
        org = Org(made.id, owner)
        r = await owner.http.post(f"{org.path}/projects", json={"name": "Website", "code": "WEB"})
        assert r.status_code == 201, r.text
        org.project = r.json()
        r = await owner.http.post(
            f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "First"}
        )
        assert r.status_code == 201, r.text
        org.task = r.json()
        r = await owner.http.post(
            f"{org.path}/projects/{org.project['id']}/labels", json={"name": "Hidden label"}
        )
        assert r.status_code == 201, r.text
        org.label = r.json()
        r = await owner.http.post(
            f"{org.path}/projects/{org.project['id']}/fields",
            json={"name": "Hidden field", "kind": "text"},
        )
        assert r.status_code == 201, r.text
        org.extra = r.json()
        r = await owner.http.post(
            f"{org.path}/projects/{org.project['id']}/views",
            json={"name": "Hidden view", "shared": True, "settings": {"q": "hidden"}},
        )
        assert r.status_code == 201, r.text
        org.view = r.json()
        r = await owner.http.post(
            f"{org.path}/calendars", json={"name": "Office days", "weekdays": [0, 1, 2, 3, 4]}
        )
        assert r.status_code == 201, r.text
        org.calendar = r.json()
        r = await owner.http.post(
            f"{org.path}/templates", json={"name": "Usual"} | as_template(org)
        )
        assert r.status_code == 201, r.text
        org.template = r.json()
        await self._work_some_hours(org)
        r = await owner.http.post(
            f"{org.path}/comments", json={"task_id": org.task["id"], "body": said("Hidden words")}
        )
        assert r.status_code == 201, r.text
        org.comment = r.json()["comment"]
        org.file = await self.file(org, owner, "Hidden plan.txt", b"hidden", task_id=org.task["id"])
        r = await owner.http.post(
            f"{org.path}/uploads",
            json={"project_id": org.project["id"], "name": "Hidden half.txt", "size": 5},
        )
        assert r.status_code == 201, r.text
        org.upload = r.json()
        await self.scanned()
        org.member = await self.join(org)
        r = await owner.http.post(
            f"{org.path}/members/{org.member.id}/time-off",
            json={"first_on": "2026-03-09", "last_on": "2026-03-10"},
        )
        assert r.status_code == 201, r.text
        org.away = r.json()
        r = await owner.http.post(
            f"{org.path}/teams", json={"name": "Design", "member_ids": [str(org.member.id)]}
        )
        assert r.status_code == 201, r.text
        org.team = r.json()
        contact = {"name": "Secret Contact", "email": "contact@client.test"}
        r = await owner.http.post(
            f"{org.path}/clients", json={"name": "Client", "currency": "EUR", "contacts": [contact]}
        )
        assert r.status_code == 201, r.text
        org.client = r.json()
        org.viewer = await self.join(org, project_role="viewer")
        asking = await self.person("asking")
        org.invitation, org.domain, org.request = uuid7(), uuid7(), uuid7()
        async with self.run.db.transaction(Module.IDENTITY, org_id=org.id, user_id=owner.id) as tx:
            await tx.run(
                "INSERT INTO identity.invitation (id, org_id, email, role, invited_by, expires_at)"
                " VALUES (:id, :org, :email, 'member', :by, now() + interval '7 days')",
                id=org.invitation, org=org.id, email=f"{org.invitation}@example.test", by=owner.id,
            )  # fmt: skip
            await tx.run(
                "INSERT INTO identity.domain (id, org_id, name) VALUES (:id, :org, :name)",
                id=org.domain, org=org.id, name=f"{org.domain}.test",
            )  # fmt: skip
            await tx.run(
                "INSERT INTO identity.join_request (id, org_id, user_id) VALUES (:id, :org, :who)",
                id=org.request, org=org.id, who=asking.id,
            )  # fmt: skip
        return org

    async def _work_some_hours(self, org: Org) -> None:
        """An open entry, a submitted one in the week before it, and a running timer."""
        about = {"project_id": org.project["id"], "note": "Hidden note"}
        for day in ("2026-03-03", "2026-03-10"):
            r = await org.owner.http.post(
                f"{org.path}/time-entries", json=about | {"worked_on": day, "seconds": 3600}
            )
            assert r.status_code == 201, r.text
            org.time = r.json()
        r = await org.owner.http.post(f"{org.path}/weeks/2026-03-02/submit")
        assert r.status_code == 200, r.text
        org.sheet = r.json()["timesheets"][0]
        today = datetime.now(UTC).date().isoformat()
        r = await org.owner.http.post(f"{org.path}/timer", json=about | {"today": today})
        assert r.status_code == 201, r.text

    async def throw_away(self, org: Org) -> None:
        """Gives it a task in the trash, a deleted project, a bulk change, a dependency,
        a task that repeats, and a project that was billed for something."""
        http = org.owner.http
        await self._bill(org)
        r = await http.post(
            f"{org.path}/projects/{org.project['id']}/clients",
            json={"email": f"hidden-client-{uuid7()}@client.test"},
        )
        assert r.status_code == 200, r.text
        org.guest = r.json()["invitations"][0]
        async with self.run.db.transaction(
            Module.PLATFORM, org_id=org.id, user_id=org.owner.id
        ) as tx:
            await support.allow(tx, 1)
            org.whole = uuid7()
            await tx.run(
                "INSERT INTO platform.whole_export (org_id, id, asked_by, state, expires_at)"
                " VALUES (:org, :id, :by, 'ready', now() + interval '1 day')",
                org=org.id, id=org.whole, by=org.owner.id,
            )  # fmt: skip
        async with self.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
            org.key_id = uuid7()
            await tx.run(
                "INSERT INTO identity.api_key (org_id, id, user_id, name, starts_with, hash,"
                "   may_write, expires_at)"
                " VALUES (:org, :id, :user, 'Reports', 'stm_abcdef', :hash, false,"
                "   now() + interval '1 day')",
                org=org.id, id=org.key_id, user=org.owner.id, hash=org.key_id.bytes,
            )  # fmt: skip
            await tx.run(
                "INSERT INTO identity.sso (org_id, kind, issuer, client_id, sealed_secret)"
                " VALUES (:org, 'oidc', 'https://sso.nowhere.test', 'hidden-client', :sealed)",
                org=org.id, sealed=keys().seal("sso", b"hidden", org.id),
            )  # fmt: skip
        async with self.run.db.transaction(Module.AI, org_id=org.id) as tx:
            org.connection = uuid7()
            await tx.run(
                "INSERT INTO ai.connection"
                " (org_id, id, speaks, address, model, sealed_key, added_by, used) VALUES"
                " (:org, :id, 'openai', 'https://hidden.nowhere.test', 'hidden', :sealed, :by,"
                "  true)",
                org=org.id, id=org.connection, by=org.owner.id,
                sealed=keys().seal("ai", b"hidden", org.connection),
            )  # fmt: skip
            await self.found_able(tx, org.connection)
            org.ai_run = uuid7()
            await tx.run(
                "INSERT INTO ai.run (org_id, id, feature, project_id, asker_id)"
                " VALUES (:org, :id, 'try_out', :project, :by)",
                org=org.id, id=org.ai_run, project=org.project["id"], by=org.owner.id,
            )  # fmt: skip
            # Of another one, which is done
            done, org.ai_proposal = uuid7(), uuid7()
            await tx.run(
                "INSERT INTO ai.run (org_id, id, feature, project_id, asker_id, ended_at, how)"
                " VALUES (:org, :id, 'try_out', :project, :by, now(), 'done')",
                org=org.id, id=done, project=org.project["id"], by=org.owner.id,
            )  # fmt: skip
            await tx.run(
                "INSERT INTO ai.proposal (org_id, id, run_id, draft, facts)"
                " VALUES (:org, :id, :run, '[]', '{}')",
                org=org.id, id=org.ai_proposal, run=done,
            )  # fmt: skip
        r = await http.post(
            f"{org.path}/tasks",
            json={"project_id": org.project["id"], "title": "Hidden launch", "milestone": True},
        )
        assert r.status_code == 201, r.text
        r = await http.post(f"{org.path}/approvals", json={"task_id": r.json()["id"]})
        assert r.status_code == 201, r.text
        org.approval = r.json()
        words = {"project_id": org.project["id"], "body": said("Hidden question")}
        r = await http.post(f"{org.path}/comments", json=words | {"audience": "client"})
        assert r.status_code == 201, r.text
        org.asked = r.json()["comment"]
        org.shown = await self.file(org, org.owner, "Hidden plan.txt", b"For the client")
        await self.scanned()
        r = await http.post(f"{org.path}/files/{org.shown['id']}/versions/1/share")
        assert r.status_code == 200, r.text
        r = await http.post(
            f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "Hidden cause"}
        )
        assert r.status_code == 201, r.text
        org.before = r.json()
        r = await http.put(
            f"{org.path}/tasks/{org.task['id']}/dependencies/{org.before['id']}", json={}
        )
        assert r.status_code == 200, r.text
        r = await http.post(
            f"{org.path}/tasks",
            json={
                "project_id": org.project["id"], "title": "Hidden series", "due_on": "2099-01-05"
            },
        )  # fmt: skip
        org.series = r.json()
        r = await http.put(f"{org.path}/tasks/{org.series['id']}/repeat", json={"unit": "day"})
        assert r.status_code == 200, r.text
        r = await http.post(
            f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "Binned"}
        )
        org.trashed = r.json()
        r = await http.post(f"{org.path}/projects", json={"name": "Gone", "code": "GONE"})
        org.deleted = r.json()
        for path in (f"tasks/{org.trashed['id']}", f"projects/{org.deleted['id']}"):
            r = await http.delete(f"{org.path}/{path}")
            assert r.status_code == 204, r.text
        project = f"{org.path}/projects/{org.project['id']}"
        picked = {"tasks": [{"id": org.task["id"], "version": 1}]}
        r = await http.post(
            f"{project}/bulk-copy", json=picked | {"to_project_id": org.project["id"]}
        )
        assert r.status_code == 200, r.text
        org.bulk = r.json()

    async def found_able(self, tx: Tx, connection_id: UUID, level: str = "full") -> None:
        """As if the model had been tested. The tests themselves are in test_ai_probing.py."""
        await tx.run("DELETE FROM ai.probe WHERE org_id = :org AND connection_id = :of",
                     org=tx.org_id, of=connection_id)  # fmt: skip
        await tx.run(
            "INSERT INTO ai.probe (org_id, id, connection_id, why, ended_at, level)"
            " VALUES (:org, :id, :of, 'added', now(), :level)",
            org=tx.org_id, id=uuid7(), of=connection_id, level=level,
        )  # fmt: skip

    async def _bill(self, org: Org) -> None:
        async def post(path: str, body: Any = None, version: int = 1) -> Any:
            r = await org.owner.http.post(
                org.path + path, json=body, headers={"If-Match": f'"{version}"'}
            )
            assert r.status_code in (200, 201), r.text
            return r.json()

        org.job_role = await post("/job-roles", {"name": "Designer"})
        project = org.project["id"]
        rate = {"amount_minor": 987654, "valid_from": "2026-01-01"}
        org.card = await post(
            "/rate-cards", {"project_id": project, "currency": "EUR", "rates": [rate]}
        )
        spent = {
            "project_id": project, "spent_on": "2026-03-05", "description": "Hidden cost",
            "amount_minor": 12345, "currency": "EUR",
        }  # fmt: skip
        billed = await post("/expenses", spent)
        await post(f"/expenses/{billed['id']}/approve")
        org.export = await post(
            "/exports/billing", {"project_ids": [project], "through_on": "2026-03-31"}
        )
        org.expense = await post("/expenses", spent)

    async def join(self, org: Org, org_role: OrgRole = "member", project_role: str = "") -> Person:
        p = await self.person(project_role or org_role)
        await self.add(org, p, org_role)
        if project_role:
            async with self.run.db.transaction(
                Module.WORK, org_id=org.id, user_id=org.owner.id
            ) as tx:
                await members.add(tx, self.run.authz, UUID(org.project["id"]), p.id, project_role)
        return p


@dataclass
class Letter:
    kind: str
    text: str

    @property
    def token(self) -> str:
        return self.text.rpartition("#")[2].strip()


async def letters(world: World, email: str) -> list[Letter]:
    """What was written to this address, oldest first, as it would be sent."""
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        rows = await tx.all(
            "SELECT id FROM identity.mail WHERE recipient = :to ORDER BY id", to=email.lower()
        )
    found = [await mails.find(world.run.db, r.id) for r in rows]
    return [Letter(m.kind, m.text) for m in found if m]


async def newest(world: World, email: str, kind: str) -> Letter:
    letter = (await letters(world, email))[-1]
    assert letter.kind == kind, letter
    return letter


async def audited(world: World, org: Org) -> list[tuple[str, dict[str, Any]]]:
    """What this organization's audit log will hold, once Background has caught up."""
    relay = create_async_engine(settings().relay_database_url)
    while await Relay(relay).run_once():
        pass
    async with relay.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT envelope FROM events.event_log WHERE org_id = :o"
                " AND topic = 'audit.events' ORDER BY position"
            ),
            {"o": org.id},
        )
        found = [r.envelope for r in rows]
    await relay.dispose()
    return [(e["data"]["action"], e) for e in found]


def app_code() -> str:
    """A code from the authenticator app everyone here has. Each works once, so tests that need
    two for one person use `later`."""
    return totp.code(SECRET, totp.now())


def later_code() -> str:
    return totp.code(SECRET, totp.now() + 1)
