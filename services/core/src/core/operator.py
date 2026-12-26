"""Commands for the people who run the platform, until there is an operator console.

    python -m core.operator held                     organizations waiting for a look
    python -m core.operator approve ORG              let one start
    python -m core.operator refuse ORG               close it
    python -m core.operator reset ORG EMAIL          email someone a way back in
    python -m core.operator check-audit              check the audit log now

Before `reset`, make sure by another route that the person is who they say.
"""

import asyncio
import sys
from uuid import UUID

from core.identity import operator_view
from core.kit.config import settings
from core.kit.db import Database, engine
from core.kit.errors import Problem
from core.platform import audit_log


async def main(argv: list[str]) -> str:
    db, relay = Database(settings().database_url), engine(settings().relay_database_url)
    try:
        match argv:
            case ["held"]:
                rows = await operator_view.held(relay)
                return "\n".join(
                    f"{r.id}  {r.created_at:%Y-%m-%d %H:%M}  {r.held_reason:<18} {r.name}"
                    for r in rows
                ) or "Nothing is waiting"  # fmt: skip
            case ["approve" | "refuse" as word, org]:
                name = await operator_view.decide(db, UUID(org), approve=word == "approve")
                return f"{name} is {'open' if word == 'approve' else 'closed'}"
            case ["reset", org, email]:
                await operator_view.reset(db, UUID(org), email)
                return "They have been sent a link, valid for 24 hours"
            case ["check-audit"]:
                broken = await audit_log.check(relay)
                return f"ALTERED: {broken}" if broken else "The audit log is intact"
            case _:
                return str(__doc__)
    except Problem as e:
        raise SystemExit(e.title) from e
    finally:
        await db.close()
        await relay.dispose()


if __name__ == "__main__":
    print(asyncio.run(main(sys.argv[1:])))
