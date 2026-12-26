"""Development data: two organizations that must never see each other.

    python -m core.seed

Everyone signs in with the password below. It exists only in this file and only works locally.
"""

import asyncio
from uuid import UUID

from core.identity import service as identity
from core.kit.config import settings
from core.kit.db import Module
from core.kit.runtime import Runtime
from core.work import service as work

PASSWORD = "local development only"  # noqa: S105

ORGS = (
    (
        "Northwind Studio",
        ("ada@northwind.test", "Ada Lindqvist"),
        [("ben@northwind.test", "Ben Okafor", "contributor"),
         ("cleo@northwind.test", "Cleo Marsh", "viewer")],
        ("Harbor website", "WEB"),
        ["Agree the sitemap", "Design the home page", "Build the booking form", "Load test"],
    ),
    (
        "Tidewater Consulting",
        ("dana@tidewater.test", "Dana Reyes"),
        [("eli@tidewater.test", "Eli Novak", "manager")],
        ("Warehouse rollout", "WHS"),
        ["Survey the site", "Order scanners"],
    ),
)  # fmt: skip


async def main() -> None:
    if settings().env != "local":
        raise SystemExit("Seed data is for local use only")
    run = await Runtime.start()
    try:
        first = await identity.sign_in_with_password(run.db, ORGS[0][1][0], PASSWORD)
        if first:
            print("Already seeded")
            return
        for name, (email, person), others, (project_name, code), titles in ORGS:
            owner = await identity.create_user(run.db, email=email, name=person, password=PASSWORD)
            org = await identity.create_organization(run.db, run.authz, name=name, owner=owner)
            people: list[tuple[UUID, str]] = []
            for e, n, role in others:
                user = await identity.create_user(run.db, email=e, name=n, password=PASSWORD)
                await identity.add_member(
                    run.db, run.authz, org_id=org, actor=owner, user_id=user, role="member"
                )
                people.append((user, role))
            async with run.db.transaction(Module.WORK, org_id=org, user_id=owner) as tx:
                project = await work.create_project(
                    tx, run.authz, name=project_name, code=code, visibility="private", lead=owner
                )
                for user, role in people:
                    await work.add_project_member(
                        tx, run.authz, project_id=project.id, user_id=user, role=role
                    )
                for title in titles:
                    await work.create_task(
                        tx,
                        project.id,
                        {
                            "title": title,
                            "status_id": None,
                            "priority": 2,
                            "owner_id": owner,
                            "start_on": None,
                            "due_on": None,
                            "estimate_secs": None,
                        },
                    )
            print(f"Seeded {name}: {email}")
    finally:
        await run.close()


if __name__ == "__main__":
    asyncio.run(main())
