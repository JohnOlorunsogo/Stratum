"""Two organizations that must never see each other, built through the real API."""

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid7

import httpx
from fastapi import FastAPI

from core.identity import service as identity
from core.identity.public import SESSION_COOKIE
from core.kit.db import Module
from core.kit.runtime import Runtime
from core.work import service as work

PASSWORD = "correct horse battery"


@dataclass
class Person:
    id: UUID
    http: httpx.AsyncClient


@dataclass
class Org:
    id: UUID
    owner: Person
    project: dict[str, Any] = field(default_factory=dict)
    task: dict[str, Any] = field(default_factory=dict)

    @property
    def path(self) -> str:
        return f"/v1/orgs/{self.id}"


class World:
    def __init__(self, app: FastAPI) -> None:
        self.app = app
        self.run: Runtime = app.state.runtime
        self.a: Org
        self.b: Org

    async def person(self, name: str) -> Person:
        email = f"{name}-{uuid7()}@example.test"
        user_id = await identity.create_user(self.run.db, email=email, name=name, password=PASSWORD)
        http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, raise_app_exceptions=False),
            base_url="http://core.test",
        )
        done = await http.post("/v1/auth/dev-sign-in", json={"email": email, "password": PASSWORD})
        assert done.status_code == 204, done.text
        assert SESSION_COOKIE in http.cookies
        return Person(user_id, http)

    async def org(self, name: str) -> Org:
        owner = await self.person(f"{name}-owner")
        org_id = await identity.create_organization(
            self.run.db, self.run.authz, name=name, owner=owner.id
        )
        org = Org(org_id, owner)
        r = await owner.http.post(f"{org.path}/projects", json={"name": "Website", "code": "WEB"})
        assert r.status_code == 201, r.text
        org.project = r.json()
        r = await owner.http.post(
            f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "First"}
        )
        assert r.status_code == 201, r.text
        org.task = r.json()
        return org

    async def join(self, org: Org, org_role: str = "member", project_role: str = "") -> Person:
        p = await self.person(project_role or org_role)
        await identity.add_member(
            self.run.db,
            self.run.authz,
            org_id=org.id,
            actor=org.owner.id,
            user_id=p.id,
            role=org_role,  # type: ignore[arg-type]
        )
        if project_role:
            async with self.run.db.transaction(
                Module.WORK, org_id=org.id, user_id=org.owner.id
            ) as tx:
                await work.add_project_member(
                    tx,
                    self.run.authz,
                    project_id=UUID(org.project["id"]),
                    user_id=p.id,
                    role=project_role,
                )
        return p
