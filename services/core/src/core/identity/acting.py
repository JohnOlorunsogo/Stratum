"""Acting for a person who is not here: what they asked for goes on after their session."""

from uuid import UUID

from core.identity import accounts
from core.identity.api_keys import SEEN
from core.identity.sessions import Entry, need_of
from core.kit.db import Database, Module
from core.kit.plans import Standing

# There is no session, so nobody can be one of them
_NONE = UUID(int=0)


async def enter(db: Database, user_id: UUID, org_id: UUID) -> Entry | None:
    """As strict as the door is for a session, as far as that can be known without one. None when
    they do not work here, or may not come in right now. Guests never act this way."""
    async with db.transaction(Module.IDENTITY, org_id=org_id, user_id=user_id) as tx:
        r = await tx.one(
            "SELECT m.role, m.extras, m.locked_at, o.status, o.members_create_projects,"
            "       o.plan, o.ends_at, o.agreed, o.require_sso, o.require_second_factor,"
            "       o.sso_since IS NOT NULL AND m.role <> 'owner' AND EXISTS ("
            "         SELECT FROM identity.sso_person p WHERE p.org_id = m.org_id"
            "          AND p.user_id = m.user_id AND p.seen_at > now() - :seen) AS came_through"
            " FROM identity.membership m"
            " JOIN identity.organization o ON o.id = m.org_id AND o.status <> 'closed'"
            " WHERE m.org_id = :org AND m.user_id = :who AND m.ended_at IS NULL"
            "   AND m.role <> 'guest'",
            org=org_id, who=user_id, seen=SEEN,
        )  # fmt: skip
        if r is None or need_of(org_id, r, None):
            return None
        # An organization's own system sees to second factors
        if not r.came_through:
            if r.require_sso and r.role != "owner":
                return None
            if r.require_second_factor and not await accounts.has_second_factor(tx, user_id):
                return None
    return Entry(
        user_id, _NONE, r.role, None, tuple(r.extras), r.members_create_projects, Standing.of(r)
    )
