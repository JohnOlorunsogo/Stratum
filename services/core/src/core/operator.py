"""Commands for the people who run the platform. The rest is in the operator console.

python -m core.operator operators                who can use the console
python -m core.operator add EMAIL NAME           a link to set up a key, for 24 hours. Also for
                                                 an operator who lost theirs
python -m core.operator end EMAIL                they are no operator any more, at once
python -m core.operator forget EMAIL             delete the account of someone who asked for it and
                                                 cannot sign in. First make sure that it is them
python -m core.operator reseal                   after a new secret key: close with it what the old
                                                 one closed. Only then may the old one go
python -m core.operator check-audit              check the audit log now
"""

import asyncio
import sys

from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai import connections
from core.console import staff
from core.console.store import Store
from core.identity.accounts import id_for_email
from core.identity.former import delete_account
from core.identity.resealing import reseal
from core.kit.config import settings
from core.kit.db import Module, engine
from core.kit.errors import Problem
from core.kit.runtime import Runtime
from core.platform import audit_log


async def _forget(email: str) -> str:
    run = await Runtime.start()
    try:
        async with run.db.transaction(Module.IDENTITY, org_id=None) as tx:
            who = await id_for_email(tx, email.strip().lower())
        if who is None:
            return "Nobody has that email address"
        async with run.db.transaction(Module.IDENTITY, org_id=None, user_id=who) as tx:
            await delete_account(tx, run.authz)
        return "Their account is deleted"
    finally:
        await run.close()


async def _reseal(relay: AsyncEngine) -> str:
    run = await Runtime.start()
    try:
        done = await reseal(relay, run.db) + await connections.reseal(relay, run.db)
        return f"{done} secrets are closed with the new key now. The rest already were"
    finally:
        await run.close()


async def main(argv: list[str]) -> str:
    store, relay = Store(), engine(settings().relay_database_url)
    try:
        match argv:
            case ["operators"]:
                rows = await staff.listed(store)
                return "\n".join(
                    f"{r.email}  {r.name}  "
                    + ("no key yet" if not r.keys else
                       f"last here {r.seen_at:%Y-%m-%d %H:%M}" if r.seen_at else "never here")
                    for r in rows
                ) or "Nobody yet"  # fmt: skip
            case ["add", email, *name] if name and "@" in email:
                return await staff.invite(store, email, " ".join(name))
            case ["end", email]:
                await staff.end(store, email)
                return f"{email} is no operator any more"
            case ["forget", email]:
                return await _forget(email)
            case ["reseal"]:
                return await _reseal(relay)
            case ["check-audit"]:
                broken = await audit_log.check(relay)
                return f"ALTERED: {broken}" if broken else "The audit log is intact"
            case _:
                return str(__doc__)
    except Problem as e:
        raise SystemExit(e.title) from e
    finally:
        await store.close()
        await relay.dispose()


if __name__ == "__main__":
    print(asyncio.run(main(sys.argv[1:])))
