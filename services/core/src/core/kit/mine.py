"""What a person may take along of what they did in one organization: only what they wrote or
entered themself. Names and titles that others wrote are the organization's, so they are ids."""

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from core.kit.db import Module
from core.kit.runtime import Runtime

type Mine = dict[str, list[dict[str, Any]]]


async def mine(
    run: Runtime, module: Module, org_id: UUID, user_id: UUID, parts: Mapping[str, str]
) -> Mine:
    """`parts` has a statement for each list, with :org and :who."""
    async with run.db.transaction(module, org_id=org_id) as tx:
        return {
            name: [dict(r._mapping) for r in await tx.all(sql, org=org_id, who=user_id)]
            for name, sql in parts.items()
        }
