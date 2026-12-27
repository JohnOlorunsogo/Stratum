"""After a new secret key: seal again what the old one closed, so that the old one can go."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.db import Database, Module
from core.kit.keys import keys

_AT_A_TIME = 500


async def reseal(relay: AsyncEngine, db: Database) -> int:
    """How many were still closed with an older key. Safe to stop and to run again."""
    done, after = 0, None
    while True:
        async with db.transaction(Module.IDENTITY, org_id=None) as tx:
            rows = await tx.all(
                "SELECT id, user_id, sealed_secret FROM identity.credential"
                " WHERE kind = 'totp' AND (CAST(:after AS uuid) IS NULL OR id > :after)"
                " ORDER BY id LIMIT :most FOR UPDATE",
                after=after, most=_AT_A_TIME,
            )  # fmt: skip
            for row in rows:
                if new := keys().reseal("totp", row.sealed_secret, row.user_id):
                    done += await tx.run(
                        "UPDATE identity.credential SET sealed_secret = :new WHERE id = :id",
                        new=new, id=row.id,
                    )  # fmt: skip
        if not rows:
            break
        after = rows[-1].id

    async with relay.connect() as conn:
        orgs = (await conn.scalars(text("SELECT id FROM identity.organization"))).all()
    for org in orgs:
        async with db.transaction(Module.IDENTITY, org_id=org) as tx:
            sealed = await tx.value(
                "SELECT sealed_secret FROM identity.sso WHERE org_id = :org FOR UPDATE", org=org
            )
            if sealed and (new := keys().reseal("sso", sealed, org)):
                done += await tx.run(
                    "UPDATE identity.sso SET sealed_secret = :new WHERE org_id = :org",
                    new=new, org=org,
                )  # fmt: skip
    return done
