"""An export of everything: that nothing is forgotten, and that nothing of others is in it."""

import base64
import csv
import io
import json
import os
import re
import zipfile
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from core.kit.config import settings
from core.kit.db import Module
from core.kit.storage import StorageError
from core.kit.taking import PLUMBING
from core.platform import exports
from tests.world import Org, Person, World, audited, letters


async def work(world: World) -> None:
    """As Background would, until nothing waits."""
    relay = create_async_engine(settings().relay_database_url)
    while await exports.make_next(relay, world.run):
        pass
    await relay.dispose()


async def asked(org: Org, who: Person | None = None) -> str:
    r = await (who or org.owner).http.post(f"{org.path}/exports")
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def state(org: Org) -> dict[str, Any]:
    found: dict[str, Any] = (await org.owner.http.get(f"{org.path}/exports")).json()[0]
    return found


async def fetched(org: Org, export: str) -> zipfile.ZipFile:
    r = await org.owner.http.post(f"{org.path}/exports/{export}/link")
    assert r.status_code == 200, r.text
    async with httpx.AsyncClient() as http:
        r = await http.get(r.json()["url"])
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.testzip() is None
    return z


def table(z: zipfile.ZipFile, name: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads(z.read(f"json/{name}.json"))
    return found


async def test_no_table_or_column_is_forgotten(world: World) -> None:
    async with create_async_engine(settings().relay_database_url).connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT n.nspname AS module, c.relname AS name, a.attname AS col"
                " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0"
                "   AND NOT a.attisdropped"
                " WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition"
                "   AND n.nspname = ANY(:modules)"
            ),
            {"modules": [m.value for m in Module]},
        )
        there = {(r.module, r.name, r.col) for r in rows}
    assert len(there) > 300
    explained = set()
    for taking in exports.TAKINGS:
        m = taking.module.value
        for t in taking.tables:
            source = t.source.split()[0].removeprefix(f"{m}.")
            sql = " ".join(c.sql for c in t.columns)
            explained |= {(m, source, c) for c in re.findall(r"\bt\.(\w+)", sql)}
        for what in taking.left_out:
            name, _, col = what.partition(".")
            assert any(x[:2] == (m, name) and col in ("", x[2]) for x in there), what
            explained |= {x for x in there if x[:2] == (m, name) and col in ("", x[2])}
    assert {x for x in there - explained if x[2] not in PLUMBING} == set()
    assert {t.module for t in exports.TAKINGS} == set(Module)


async def test_all_of_it_and_nothing_of_others(world: World) -> None:
    org, other = await world.org("Whole"), await world.org("Other")
    for o in (org, other):
        await world.throw_away(o)
    lead = await world.join(org)
    r = await lead.http.post(f"{org.path}/projects", json={"name": "=Secret plans", "code": "PRIV"})
    private = r.json()["id"]
    body = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "Zuerst messen"}]}]}  # fmt: skip
    r = await lead.http.post(
        f"{org.path}/tasks",
        json={"project_id": private, "title": "Tief", "owner_id": str(lead.id)},
    )
    task = r.json()
    r = await lead.http.patch(
        f"{org.path}/tasks/{task['id']}", json={"description": body},
        headers={"If-Match": f'"{task["version"]}"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    content = b"plan " * 1000
    await world.file(org, lead, 'a/b:"plan".txt', content, project_id=private)
    await world.file(org, lead, "unchecked.txt", b"later", project_id=private)
    await world.scanned()

    export = await asked(org)
    assert (await state(org))["state"] == "waiting"
    await work(world)
    now = await state(org)
    assert (now["state"], now["asked_by_name"]) == ("ready", "Whole-owner")
    z = await fetched(org, export)
    assert now["size"] == z.fp.getbuffer().nbytes  # type: ignore[union-attr]

    assert [o["id"] for o in table(z, "organization")] == [str(org.id)]
    assert {p["id"] for p in table(z, "people")} >= {str(org.owner.id), str(lead.id)}
    assert {"WEB", "PRIV"} <= {p["code"] for p in table(z, "projects")}
    found = next(t for t in table(z, "tasks") if t["id"] == task["id"])
    assert found["description"] == body
    sheet = csv.DictReader(io.StringIO(z.read("csv/tasks.csv").decode()))
    line = next(t for t in sheet if t["id"] == task["id"])
    assert (line["description"], line["project_code"]) == ("Zuerst messen", "PRIV")
    names = {p["id"]: p["name"] for p in table(z, "people")}
    assert line["owner_name"] == names[str(lead.id)]
    names_of = csv.DictReader(io.StringIO(z.read("csv/projects.csv").decode()))
    assert "'=Secret plans" in {p["name"] for p in names_of}
    assert table(z, "audit_log") == [] or table(z, "audit_log")[0]["number"] == 1

    version = next(v for v in table(z, "file_versions") if v["name"].endswith('b:"plan".txt'))
    assert re.fullmatch(r"files/PRIV/(a_)?b__plan_ \(\w{12} v1\)\.txt", version["path"])
    assert z.read(version["path"]) == content
    assert {n for n in z.namelist() if n.startswith("files/")} == {
        v["path"] for v in table(z, "file_versions") if v["path"]
    }

    about = json.loads(z.read("format.json"))
    assert (
        {t["name"] for t in about["tables"]}
        == {n[5:-5] for n in z.namelist() if n.startswith("json/")}
        == {n[4:-4] for n in z.namelist() if n.startswith("csv/")}
    )
    for t in about["tables"]:
        rows = table(z, t["name"])
        assert len(rows) == t["rows"]
        assert all(list(r) == [c["name"] for c in t["columns"]] for r in rows)
    readme = z.read("README.md").decode()
    assert "`owner_id` uuid" in readme
    assert "platform" not in readme.split("## Tables")[0]

    everything = b"".join(z.read(n) for n in z.namelist()).decode()
    theirs = (other.id, other.owner.id, other.project["id"], other.task["id"])
    assert not {str(x) for x in (*theirs, other.owner.email) if str(x) in everything}
    for secret in ("sealed_secret", "secret_hash", "$argon2"):
        assert secret not in everything.split('"not_included"')[0]
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        sessions = await tx.all(
            "SELECT id FROM identity.session WHERE user_id = :id", id=org.owner.id
        )
    assert sessions
    assert not any(str(s.id) in everything for s in sessions)


async def test_more_than_fits_in_one_page_or_part(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(exports, "PART", 5_300_000)
    monkeypatch.setattr("core.kit.taking.PAGE", 7)
    org = await world.org("Long")
    for i in range(16):
        await org.owner.http.post(
            f"{org.path}/tasks", json={"project_id": org.project["id"], "title": f"Task {i}"}
        )
    content = bytes(range(256)) * 48_000  # 12 MB
    await world.file(org, org.owner, "large.bin.txt", content)
    await world.scanned()
    export = await asked(org)
    await work(world)
    z = await fetched(org, export)
    assert sorted(t["title"] for t in table(z, "tasks")) == sorted(
        ["First", *(f"Task {i}" for i in range(16))]
    )
    version = next(v for v in table(z, "file_versions") if v["size"] == len(content))
    if version["path"]:
        assert z.read(version["path"]) == content
    else:
        assert version["state"] == "blocked"


async def test_who_may(world: World) -> None:
    org = await world.org("Who")
    admin = await world.join(org, "administrator")
    member, guest = await world.join(org), await world.join(org, "guest")
    export = await asked(org, admin)
    assert [m.kind for m in await letters(world, org.owner.email)][-1] == "export_asked"
    r = await admin.http.post(f"{org.path}/exports")
    assert (r.status_code, r.json()["code"]) == (409, "export_under_way")
    r = await admin.http.post(f"{org.path}/exports/{export}/link")
    assert (r.status_code, r.json()["code"]) == (409, "export_not_there")
    await work(world)
    for who, wanted in ((member, 403), (guest, 404), (admin, 200)):
        r = await who.http.post(f"{org.path}/exports/{export}/link")
        assert r.status_code == wanted
        r = await who.http.get(f"{org.path}/exports")
        assert r.status_code == wanted
        if wanted != 200:
            assert (await who.http.post(f"{org.path}/exports")).status_code == wanted
            r = await who.http.delete(f"{org.path}/exports/{export}")
            assert r.status_code == wanted
    assert (await letters(world, admin.email))[-1].kind == "export_ready"
    kinds = [a for a, _ in await audited(world, org)]
    assert kinds.count("export.asked") == 1
    assert kinds.count("export.opened") == 1

    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        await tx.run(
            "UPDATE identity.session SET confirmed_at = now() - interval '11 minutes'"
            " WHERE id = :id", id=admin.session_id,
        )  # fmt: skip
    for path in ("exports", f"exports/{export}/link"):
        r = await admin.http.post(f"{org.path}/{path}")
        assert (r.status_code, r.json()["code"]) == (403, "confirm_sign_in")


async def test_two_at_a_time(world: World) -> None:
    """Each can be as large as all files together."""
    org = await world.org("Collector")
    first = await asked(org)
    await work(world)
    await asked(org)
    await work(world)
    r = await org.owner.http.post(f"{org.path}/exports")
    assert (r.status_code, r.json()["code"]) == (409, "exports_there")
    assert (await org.owner.http.delete(f"{org.path}/exports/{first}")).status_code == 204
    await asked(org)


async def test_a_long_table_never_lies_in_memory_whole(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, most = await world.org("Longest"), [0]
    monkeypatch.setattr(exports, "PART", 5_300_000)
    real = exports._Sending.pour

    async def seen(self: exports._Sending, *, last: bool = False) -> None:
        most[0] = max(most[0], len(self.held.bytes))
        await real(self, last=last)

    monkeypatch.setattr(exports._Sending, "pour", seen)
    # Random, so that packing it does not hide the size. Over 20 MB as CSV
    monkeypatch.setattr(
        exports, "_cells", lambda table, row, known: [base64.b64encode(os.urandom(8_000_000))] * 2
    )
    await asked(org)
    await work(world)
    assert (await state(org))["state"] == "ready"
    assert 4_000_000 < most[0] < 15_000_000


async def test_it_goes_after_a_week_or_when_removed(world: World) -> None:
    org = await world.org("Gone")
    relay = create_async_engine(settings().relay_database_url)
    # A test database kept for over a week holds expired exports from earlier runs.
    while await exports.forget_old(relay, world.run):
        pass
    first = await asked(org)
    await work(world)
    key = exports.key_of(org.id, first)  # type: ignore[arg-type]
    assert await world.run.storage.size(key)
    assert await exports.forget_old(relay, world.run) == 0
    async with world.run.db.transaction(Module.PLATFORM, org_id=org.id) as tx:
        await tx.run(
            "UPDATE platform.whole_export SET expires_at = now() - interval '1 second'"
            " WHERE org_id = :org", org=org.id,
        )  # fmt: skip
    r = await org.owner.http.post(f"{org.path}/exports/{first}/link")
    assert r.status_code == 409
    assert await exports.forget_old(relay, world.run) == 1
    assert await world.run.storage.size(key) is None
    assert (await state(org))["state"] == "gone"

    second = await asked(org)
    await work(world)
    assert (await org.owner.http.delete(f"{org.path}/exports/{second}")).status_code == 204
    assert await world.run.storage.size(exports.key_of(org.id, second)) is None  # type: ignore[arg-type]
    for _ in range(3):
        third = await asked(org)
        assert (await org.owner.http.delete(f"{org.path}/exports/{third}")).status_code == 204
    r = await org.owner.http.post(f"{org.path}/exports")
    assert (r.status_code, r.json()["code"]) == (429, "too_many_exports")
    await work(world)
    assert (await state(org))["state"] == "gone"
    await relay.dispose()


async def test_removed_while_it_is_made(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    org = await world.org("Meanwhile")
    export = await asked(org)
    write = exports._write

    async def and_removed(*args: Any) -> None:
        await write(*args)
        r = await org.owner.http.delete(f"{org.path}/exports/{export}")
        assert r.status_code == 204

    monkeypatch.setattr(exports, "_write", and_removed)
    await work(world)
    assert (await state(org))["state"] == "gone"
    key = exports.key_of(org.id, export)  # type: ignore[arg-type]
    assert await world.run.storage.size(key) is None


async def test_it_begins_again(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    org = await world.org("Again")
    export = await asked(org)

    async def later(by: timedelta) -> None:
        async with world.run.db.transaction(Module.PLATFORM, org_id=org.id) as tx:
            await tx.run(
                "UPDATE platform.whole_export SET alive_at = alive_at - CAST(:by AS interval)"
                " WHERE org_id = :org", by=by, org=org.id,
            )  # fmt: skip

    # The process ends in the middle: nothing is tidied, and nobody says so
    async with world.run.db.transaction(Module.PLATFORM, org_id=org.id) as tx:
        await tx.run(
            "UPDATE platform.whole_export SET state = 'making', tries = 1, alive_at = now()"
            " WHERE org_id = :org", org=org.id,
        )  # fmt: skip
    await work(world)
    assert (await state(org))["state"] == "making"
    await later(timedelta(minutes=3))

    write = exports._write

    async def fails(*_: Any) -> None:
        raise StorageError("no answer")

    monkeypatch.setattr(exports, "_write", fails)
    await work(world)
    assert (await state(org))["state"] == "waiting"
    await work(world)  # Not at once
    assert (await state(org))["state"] == "waiting"
    await later(timedelta(minutes=3))
    monkeypatch.setattr(exports, "_write", write)
    await work(world)
    assert (await state(org))["state"] == "ready"
    await fetched(org, export)

    monkeypatch.setattr(exports, "_write", fails)
    await asked(org)
    for _ in range(3):
        await work(world)
        await later(timedelta(minutes=5))
    assert (await state(org))["state"] == "failed"
    assert (await letters(world, org.owner.email))[-1].kind == "export_failed"


async def test_a_line_that_breaks(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    content = bytes(range(256)) * 4000
    await world.run.storage.put("broken-line", content, "application/octet-stream")
    read = world.run.storage.read
    starts: list[int] = []

    async def breaks(key: str, *, at: int = 0) -> Any:
        starts.append(at)
        async for piece in read(key, chunk=100_000, at=at):
            yield piece
            if len(starts) < 4:
                raise StorageError("the line broke")

    async def at_once(_: float) -> None: ...

    monkeypatch.setattr(world.run.storage, "read", breaks)
    monkeypatch.setattr("core.kit.storage.asyncio.sleep", at_once)
    assert b"".join([p async for p in world.run.storage.read_on("broken-line")]) == content
    assert starts == [0, 100_000, 200_000, 300_000]
