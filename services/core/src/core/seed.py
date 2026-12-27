"""Development data: two organizations that must never see each other.

    python -m core.seed

Everyone signs in with the password and authenticator secret below. Both exist only in this file
and only work locally. `make code` prints the current code.
"""

import asyncio
import sys
from uuid import UUID

from core.identity import accounts, buying, organizations, passwords, totp
from core.identity.accounts import New
from core.kit.config import settings
from core.kit.db import Module
from core.kit.runtime import Runtime
from core.work import members, projects, tasks

PASSWORD = "local development only"  # noqa: S105
APP_SECRET = b"stratum local only.."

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


async def person(run: Runtime, email: str, name: str) -> UUID:
    made = await passwords.make(PASSWORD)
    async with run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        user_id = await accounts.create(tx, email=email, name=name)
        await accounts.add_method(tx, user_id, New("password", secret_hash=made))
        await accounts.add_method(tx, user_id, New("totp", totp_secret=APP_SECRET))
    return user_id


async def main() -> None:
    if settings().env != "local":
        raise SystemExit("Seed data is for local use only")
    run = await Runtime.start()
    try:
        async with run.db.transaction(Module.IDENTITY, org_id=None) as tx:
            if await accounts.id_for_email(tx, ORGS[0][1][0]):
                print("Already seeded")
                return
        for name, (email, owner_name), others, (project_name, code), titles in ORGS:
            owner = await person(run, email, owner_name)
            org = (
                await organizations.create(run.db, run.authz, name=name, owner=owner, check=False)
            ).id
            async with run.db.transaction(Module.IDENTITY, org_id=org) as tx:
                await buying.put(tx, "business", None, answer=None, failing=False)
                # The journeys invite a client each time they run
                await tx.run(
                    "UPDATE identity.organization SET agreed = :room WHERE id = :org",
                    room='{"guests": 100000, "people": 100000}', org=org,
                )  # fmt: skip
            people: list[tuple[UUID, str]] = []
            for e, n, role in others:
                user = await person(run, e, n)
                async with run.db.transaction(Module.IDENTITY, org_id=org, user_id=owner) as tx:
                    await organizations.add_member(tx, run.authz, user, "member", [])
                people.append((user, role))
            async with run.db.transaction(Module.WORK, org_id=org, user_id=owner) as tx:
                project = await projects.create(
                    tx, run.authz, name=project_name, code=code, visibility="private", lead=owner
                )
                await projects.change(
                    tx, run.authz, project.id, project.version, {"status": "active"}
                )
                for user, role in people:
                    await members.add(tx, run.authz, project.id, user, role)
                for title in titles:
                    await tasks.create(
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
                        {owner},
                    )
            print(f"Seeded {name}: {email}")
    finally:
        await run.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["code"]:
        print(totp.code(APP_SECRET, totp.now()))
    else:
        asyncio.run(main())
