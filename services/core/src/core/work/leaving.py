"""What happens to someone's roles and open work when they leave the organization."""

from collections import defaultdict
from typing import Any
from uuid import UUID

from core.identity.public import ACCOUNT_DELETED, MEMBER_ENDED, TEAM_ENDED, roles_of, teams_of
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.work import history, tell
from core.work.base import org_of
from core.work.happenings import TASK_CHANGED
from core.work.history import Changed
from core.work.members import Kind, changed


async def open_tasks(tx: Tx, person: UUID) -> int:
    """How many tasks someone would leave behind."""
    return int(
        await tx.value(
            "SELECT count(*) FROM work.task t JOIN work.workflow_status s"
            "   ON s.org_id = t.org_id AND s.id = t.status_id"
            " JOIN work.project p ON p.org_id = t.org_id AND p.id = t.project_id"
            " WHERE t.org_id = :org AND t.owner_id = :who AND t.deleted_at IS NULL"
            "   AND s.category NOT IN ('done', 'cancelled')"
            "   AND p.deleted_at IS NULL AND p.archived_at IS NULL",
            org=org_of(tx), who=person,
        )
    )  # fmt: skip


class Leavers(Reader):
    """Leaving the organization ends every project role too. Otherwise someone invited back later
    would quietly have them all again. The same goes for a team that is removed.

    Someone's open tasks go to whoever takes over, where that opens nothing private to them, and
    lose their owner elsewhere. Finished work keeps saying who did it."""

    name = "work.leavers"
    topics = ("identity.events",)
    module = Module.WORK
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type == TEAM_ENDED.name:
            await _end_roles(tx, "team", event)
        elif event.type == ACCOUNT_DELETED.name:
            await tx.run(
                "DELETE FROM work.saved_view WHERE org_id = :org AND created_by = :who"
                " AND NOT shared",
                org=org_of(tx), who=UUID(event.subject),
            )  # fmt: skip
        elif event.type == MEMBER_ENDED.name:
            open_to_all = await _hold_projects(tx, UUID(event.subject))
            await _end_roles(tx, "user", event)
            heir, teams = await self._heir(event)
            await _hand_over(tx, event, open_to_all, heir, teams)
            await tx.run(
                "DELETE FROM work.time_off WHERE org_id = :org AND user_id = :who"
                " AND created_at <= CAST(:at AS timestamptz)",
                org=org_of(tx), who=UUID(event.subject), at=event.time,
            )  # fmt: skip

    async def _heir(self, event: Envelope) -> tuple[UUID | None, list[UUID]]:
        named = event.data.get("successor_id")
        # They may have left too since
        if named is None or UUID(named) not in await roles_of(
            self.runtime, event.orgid, [UUID(named)]
        ):
            return None, []
        return UUID(named), await teams_of(self.runtime, event.orgid, UUID(named))


async def _hold_projects(tx: Tx, who: UUID) -> set[UUID]:
    """Every project they had a part in, deleted ones too, always in the same order so that two
    such changes cannot wait for each other. Returns those the whole organization may see."""
    rows = await tx.all(
        "SELECT id, visibility FROM work.project WHERE org_id = :org AND id IN ("
        "   SELECT project_id FROM work.project_member WHERE org_id = :org AND principal_id = :who"
        "   UNION SELECT project_id FROM work.task WHERE org_id = :org AND owner_id = :who"
        "   UNION SELECT project_id FROM work.task_contributor"
        "     WHERE org_id = :org AND user_id = :who)"
        " ORDER BY id FOR NO KEY UPDATE",
        org=org_of(tx), who=who,
    )  # fmt: skip
    return {r.id for r in rows if r.visibility == "organization"}


async def _end_roles(tx: Tx, kind: Kind, event: Envelope) -> None:
    # Not what they were given after coming back, if this runs late
    for row in await tx.all(
        "DELETE FROM work.project_member WHERE org_id = :org AND principal_kind = :kind"
        " AND principal_id = :id AND created_at <= CAST(:at AS timestamptz)"
        " RETURNING project_id, role",
        org=org_of(tx), kind=kind, id=UUID(event.subject), at=event.time,
    ):  # fmt: skip
        who = "person" if kind == "user" else "team"
        await changed(
            tx, row.project_id, {who: event.subject, "role_before": row.role, "role": "none"}
        )


async def _hand_over(
    tx: Tx, event: Envelope, open_to_all: set[UUID], heir: UUID | None, teams: list[UUID]
) -> None:
    org, who = org_of(tx), UUID(event.subject)
    left: list[Any] = list(
        await tx.all(
            "SELECT t.id, t.project_id, t.owner_id, ARRAY("
            "   SELECT c.user_id FROM work.task_contributor c"
            "   WHERE c.org_id = t.org_id AND c.task_id = t.id ORDER BY 1) AS helpers"
            " FROM work.task t JOIN work.workflow_status s"
            "   ON s.org_id = t.org_id AND s.id = t.status_id"
            " WHERE t.org_id = :org AND s.category NOT IN ('done', 'cancelled') AND t.id IN ("
            "   SELECT id FROM work.task WHERE org_id = :org AND owner_id = :who"
            "   UNION SELECT task_id FROM work.task_contributor"
            "     WHERE org_id = :org AND user_id = :who)"
            # Not what they were given after coming back, if this runs late
            "   AND NOT EXISTS (SELECT FROM work.change h WHERE h.org_id = t.org_id"
            "     AND h.task_id = t.id AND h.at > CAST(:at AS timestamptz)"
            "     AND h.field IN ('created', 'owner_id', 'contributor_ids'))"
            " ORDER BY t.id FOR NO KEY UPDATE OF t",
            org=org, who=who, at=event.time,
        )
    )  # fmt: skip
    if not left:
        return
    owned = {t.project_id for t in left if t.owner_id == who}
    taken = await _where_heir_works(tx, event, owned, open_to_all, heir, teams) if heir else set()

    fields: dict[UUID, tuple[str, ...]] = {}
    notes: list[tuple[UUID, UUID | None, Changed]] = []
    for t in left:
        mine = t.owner_id == who
        owner = heir if mine and t.project_id in taken else None
        helpers = [h for h in t.helpers if h not in (who, owner)]
        if mine:
            notes.append((t.project_id, t.id, Changed("owner_id", who, owner)))
        if helpers != t.helpers:
            notes.append((t.project_id, t.id, Changed("contributor_ids", t.helpers, helpers)))
        fields[t.id] = tuple(c.field for _, task, c in notes[-2:] if task == t.id)
    await tx.run(
        "DELETE FROM work.task_contributor c USING work.task t"
        " WHERE c.org_id = :org AND c.task_id = ANY(:ids) AND t.org_id = c.org_id"
        "   AND t.id = c.task_id AND (c.user_id = :who OR (c.user_id = CAST(:heir AS uuid)"
        "     AND t.owner_id = :who AND t.project_id = ANY(:taken)))",
        org=org, ids=list(fields), who=who, heir=heir, taken=list(taken),
    )  # fmt: skip
    saved = await tx.all(
        "UPDATE work.task SET version = version + 1, owner_id = CASE"
        "   WHEN owner_id IS DISTINCT FROM :who THEN owner_id"
        "   WHEN project_id = ANY(:taken) THEN CAST(:heir AS uuid) END"
        " WHERE org_id = :org AND id = ANY(:ids) RETURNING id, project_id, version",
        org=org, ids=list(fields), who=who, heir=heir, taken=list(taken),
    )  # fmt: skip
    alike: defaultdict[tuple[UUID, tuple[str, ...]], list[tuple[UUID, int]]] = defaultdict(list)
    for r in saved:
        alike[r.project_id, fields[r.id]].append((r.id, r.version))
    for (project_id, names), those in alike.items():
        await tell.tasks(
            tx, TASK_CHANGED, project_id, those, changed=names, before=[who],
            given_to=[heir] if heir and "owner_id" in names and project_id in taken else (),
        )  # fmt: skip
    await history.note_all(tx, notes)


async def _where_heir_works(
    tx: Tx, event: Envelope, owned: set[UUID], open_to_all: set[UUID], heir: UUID, teams: list[UUID]
) -> set[UUID]:
    """Of the projects with tasks to take over, those the heir is on. They join the ones that are
    open to the organization. The others stay closed to them."""
    on = {
        r.project_id
        for r in await tx.all(
            "SELECT project_id FROM work.project_member WHERE org_id = :org"
            " AND project_id = ANY(:projects) AND role <> 'client'"
            " AND ((principal_kind = 'user' AND principal_id = :heir)"
            "   OR (principal_kind = 'team' AND principal_id = ANY(:teams)))",
            org=org_of(tx), projects=list(owned), heir=heir, teams=teams,
        )
    }  # fmt: skip
    for project_id in sorted((owned & open_to_all) - on):
        # From the moment of the handover: should the heir leave next, this role ends with the rest
        await tx.run(
            "INSERT INTO work.project_member"
            " (org_id, project_id, principal_kind, principal_id, role, created_at)"
            " VALUES (:org, :p, 'user', :heir, 'contributor', CAST(:at AS timestamptz))",
            org=org_of(tx), p=project_id, heir=heir, at=event.time,
        )  # fmt: skip
        await changed(tx, project_id, {"person": str(heir), "role": "contributor"})
        on.add(project_id)
    return on
