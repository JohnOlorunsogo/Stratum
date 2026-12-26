"""The audit log. Each record holds a hash of the one before, so a change anywhere shows."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.audit import RECORDED
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.logs import log

START = bytes(32)


class AuditRecord(BaseModel):
    seq: int
    at: datetime
    actor_id: UUID | None
    actor_name: str | None = None
    action: str
    target_kind: str
    target_id: UUID
    target_name: str | None = None
    ip: str | None
    device: str | None
    detail: dict[str, str]


def link(previous: bytes, org_id: UUID, seq: int, row: Any) -> bytes:
    """Everything a reader sees goes into the hash, in one fixed form."""
    content = json.dumps(
        [
            str(org_id), seq, str(row.event_id), row.at.astimezone(UTC).isoformat(),
            str(row.actor_id) if row.actor_id else None, row.action, row.target_kind,
            str(row.target_id), row.ip, row.device, row.detail,
        ],
        sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    )  # fmt: skip
    return hashlib.sha256(previous + content.encode()).digest()


class _New(BaseModel):
    event_id: UUID
    at: datetime
    actor_id: UUID | None
    action: str
    target_kind: str
    target_id: UUID
    ip: str | None
    device: str | None
    detail: dict[str, str]


class AuditWriter(Reader):
    name = "platform.audit"
    topics = ("audit.events",)
    module = Module.PLATFORM

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != RECORDED.name:
            return
        new = _New(
            event_id=event.id, at=datetime.fromisoformat(event.time), actor_id=event.actorid,
            target_id=UUID(event.subject),
            **{k: event.data[k] for k in ("action", "target_kind", "ip", "device", "detail")},
        )  # fmt: skip
        await tx.run(
            "INSERT INTO platform.audit_head (org_id, seq, hash) VALUES (:org, 0, :start)"
            " ON CONFLICT DO NOTHING",
            org=event.orgid, start=START,
        )  # fmt: skip
        head = await tx.one(
            "SELECT seq, hash FROM platform.audit_head WHERE org_id = :org FOR UPDATE",
            org=event.orgid,
        )
        assert head is not None  # noqa: S101
        seq, digest = head.seq + 1, link(head.hash, event.orgid, head.seq + 1, new)
        await tx.run(
            "INSERT INTO platform.audit_event (org_id, seq, event_id, at, actor_id, action,"
            " target_kind, target_id, ip, device, detail, prev_hash, hash) VALUES (:org, :seq,"
            " :event, :at, :actor, :action, :kind, :target, :ip, :device,"
            " CAST(:detail AS jsonb), :prev, :hash)",
            org=event.orgid, seq=seq, event=new.event_id, at=new.at, actor=new.actor_id,
            action=new.action, kind=new.target_kind, target=new.target_id, ip=new.ip,
            device=new.device, detail=json.dumps(new.detail), prev=head.hash, hash=digest,
        )  # fmt: skip
        await tx.run(
            "UPDATE platform.audit_head SET seq = :seq, hash = :hash WHERE org_id = :org",
            seq=seq, hash=digest, org=event.orgid,
        )  # fmt: skip


async def search(
    tx: Tx, *, before: int | None, limit: int, actor: UUID | None = None,
    action: str | None = None, since: datetime | None = None, until: datetime | None = None,
) -> list[AuditRecord]:  # fmt: skip
    """Newest first. `action` may be a whole group, such as `member`."""
    rows = await tx.all(
        "SELECT seq, at, actor_id, action, target_kind, target_id, ip, device, detail"
        " FROM platform.audit_event WHERE org_id = :org"
        " AND (CAST(:before AS bigint) IS NULL OR seq < :before)"
        " AND (CAST(:actor AS uuid) IS NULL OR actor_id = :actor)"
        " AND (CAST(:action AS text) IS NULL OR action = :action"
        "      OR split_part(action, '.', 1) = :action)"
        " AND (CAST(:since AS timestamptz) IS NULL OR at >= :since)"
        " AND (CAST(:until AS timestamptz) IS NULL OR at < :until)"
        " ORDER BY seq DESC LIMIT :n",
        org=tx.org_id, before=before, actor=actor, action=action, since=since, until=until,
        n=limit,
    )  # fmt: skip
    return [AuditRecord.model_validate(r, from_attributes=True) for r in rows]


async def check(engine: AsyncEngine) -> dict[str, int]:
    """Walk every chain. Returns the organizations with a broken one, and where it breaks."""
    broken: dict[str, int] = {}
    records = 0
    async with engine.connect() as conn:
        heads = (
            await conn.execute(text("SELECT org_id, seq, hash FROM platform.audit_head"))
        ).all()
        await conn.rollback()
        for head in heads:
            seq, digest = 0, START
            while seq < head.seq:
                rows = (
                    await conn.execute(
                        text(
                            "SELECT seq, event_id, at, actor_id, action, target_kind, target_id,"
                            " ip, device, detail, prev_hash, hash FROM platform.audit_event"
                            " WHERE org_id = :org AND seq > :seq AND seq <= :last"
                            " ORDER BY seq LIMIT 1000"
                        ),
                        {"org": head.org_id, "seq": seq, "last": head.seq},
                    )
                ).all()
                await conn.rollback()
                for row in rows:
                    expected = link(digest, head.org_id, seq + 1, row)
                    if row.seq != seq + 1 or row.prev_hash != digest or row.hash != expected:
                        broken[str(head.org_id)] = seq + 1
                        break
                    seq, digest = row.seq, row.hash
                    records += 1
                if str(head.org_id) in broken:
                    break
                if not rows:
                    broken[str(head.org_id)] = seq + 1
                    break
            if str(head.org_id) not in broken and digest != head.hash:
                broken[str(head.org_id)] = seq
        await conn.execute(
            text(
                "INSERT INTO platform.audit_check (records, broken)"
                " VALUES (:records, CAST(:broken AS jsonb))"
            ),
            {"records": records, "broken": json.dumps(broken)},
        )
        await conn.commit()
    if broken:
        log.error("audit log was altered", extra={"broken": broken})
    else:
        log.info("audit log is intact", extra={"records": records})
    return broken


async def check_is_due(engine: AsyncEngine) -> bool:
    async with engine.connect() as conn:
        return bool(
            await conn.scalar(
                text(
                    "SELECT NOT EXISTS (SELECT FROM platform.audit_check"
                    " WHERE checked_at > now() - interval '24 hours')"
                )
            )
        )
