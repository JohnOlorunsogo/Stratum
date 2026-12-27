"""FIL-1, 2, 3 and the gate of the phase: an infected file never becomes downloadable."""

import asyncio
import base64
import io
import struct
import zipfile
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from hypothesis import given
from hypothesis import strategies as st
from PIL import Image
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.collaboration.activity import ActivityFeed
from core.file import previews, scan, uploads
from core.file.cleaning import erase, forget_uploads
from core.file.files import key_of
from core.file.following import FilesOfTasks
from core.file.kinds import clean_name, is_program, kind_of
from core.kit.config import settings
from core.kit.db import Database, Module
from core.kit.events import Reader, Relay
from core.kit.storage import Missing
from tests.test_comments import say
from tests.test_money import budget
from tests.test_work import new_task
from tests.world import Org, Person, World, audited, said

# The harmless sample every scanner knows. Kept apart, so this file itself is not one
SAMPLE = base64.b64decode(
    "WDVPIVAlQEFQWzRcUFpYNTQoUF4pN0NDKTd9JEVJQ0FSLVNUQU5EQVJELUFOVElWSVJVUy1URVNULUZJTEUhJEgrSCo="
)


async def ask(org: Org, who: Person, path: str, want: int = 200, **call: Any) -> Any:
    method = call.pop("method", "GET")
    r = await who.http.request(method, f"{org.path}{path}", **call)
    assert r.status_code == want, r.text
    return r.json() if r.content else None


async def link(org: Org, who: Person, file: Any, number: int = 1, want: int = 200) -> Any:
    return await ask(org, who, f"/files/{file['id']}/versions/{number}/link", want)


async def saved(url: str) -> httpx.Response:
    async with httpx.AsyncClient() as http:
        return await http.get(url)


def zipped(name: str, content: bytes, *, deep: int = 1) -> bytes:
    for _ in range(deep):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(name, content)
        name, content = "inner.zip", out.getvalue()
    return content


def png(width: int = 60, height: int = 40) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "teal").save(out, "PNG")
    return out.getvalue()


async def catch_up(world: World, relay_engine: AsyncEngine, db: Database, *kinds: Any) -> None:
    while await Relay(relay_engine).run_once():
        pass
    for kind in kinds:
        reader: Reader = kind(relay_engine, db)
        reader.runtime = world.run  # type: ignore[attr-defined]
        while await reader.run_once():
            pass


async def drawn(world: World, relay_engine: AsyncEngine) -> None:
    while await previews.draw_next(relay_engine, world.run):
        pass


# --- the gate ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("brief.txt", SAMPLE),
        ("holiday.jpg", SAMPLE),
        ("plans.zip", zipped("plan.txt", SAMPLE)),
        ("deep.zip", zipped("plan.txt", SAMPLE, deep=5)),
    ],
)
async def test_an_infected_file_never_opens(
    world: World, relay_engine: AsyncEngine, name: str, content: bytes
) -> None:
    org = await world.org("Infected")
    file = await world.file(org, org.owner, name, content)
    key = key_of(org.id, UUID(file["latest"]["id"]))
    # Neither before the check nor after it, for nobody, in no way
    assert file["latest"]["state"] == "scanning"
    for way in ("link", "pictures"):
        refused = await ask(org, org.owner, f"/files/{file['id']}/versions/1/{way}", 409)
        assert refused["code"] == "still_checking"
    await world.scanned()
    for way in ("link", "pictures"):
        refused = await ask(org, org.owner, f"/files/{file['id']}/versions/1/{way}", 409)
        assert (refused["code"], refused["reason"]) == ("file_blocked", "virus")
    now = await ask(org, org.owner, f"/files/{file['id']}")
    assert (now["latest"]["state"], now["current"]) == ("blocked", None)
    # It is not even kept
    await erase(relay_engine, world.run)
    assert await world.run.storage.size(key) is None
    assert "file.blocked" in [a for a, _ in await audited(world, org)]


async def test_without_a_scanner_files_wait(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("Waiting")
    monkeypatch.setattr(settings(), "scanner", "127.0.0.1:1")
    file = await world.file(org, org.owner, "plan.txt", SAMPLE)
    await world.scanned()
    assert (await link(org, org.owner, file, want=409))["code"] == "still_checking"
    monkeypatch.undo()
    # It is taken up again by itself, after a while
    async with relay_engine.begin() as conn:
        await conn.execute(text("UPDATE file.version SET next_try = now() WHERE state='scanning'"))
    await world.scanned()
    assert (await link(org, org.owner, file, want=409))["code"] == "file_blocked"


@pytest.mark.parametrize(
    "answer",
    [
        b"",
        b"stream: x ERROR\0",
        b"INSTREAM size limit exceeded. ERROR\0",
        b"nonsense\0",
        b"stream: OK",
    ],
)
async def test_only_a_clear_yes_counts(monkeypatch: pytest.MonkeyPatch, answer: bytes) -> None:
    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\0")
        writer.write(answer)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setattr(settings(), "scanner", f"127.0.0.1:{port}")

    async def pieces() -> AsyncIterator[bytes]:
        yield b"abc"

    async with server:
        with pytest.raises(scan.ScannerError):
            await scan.look(pieces(), lambda _: None, at_once=1000)


@pytest.mark.parametrize("piece", [1, 7, 10])
async def test_a_large_file_is_checked_in_parts_that_overlap(
    monkeypatch: pytest.MonkeyPatch, piece: int
) -> None:
    """Whatever is no longer than the overlap is seen whole by one of them."""
    seen: list[bytes] = []

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        assert await reader.readuntil(b"\0") == b"zINSTREAM\0"
        got = b""
        while size := struct.unpack("!L", await reader.readexactly(4))[0]:
            got += await reader.readexactly(size)
        seen.append(got)
        writer.write(b"stream: Bad.Thing FOUND\0" if b"bad" in got else b"stream: OK\0")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    monkeypatch.setattr(settings(), "scanner", f"127.0.0.1:{server.sockets[0].getsockname()[1]}")
    whole = bytes(range(256)) * 2

    async def pieces(content: bytes) -> AsyncIterator[bytes]:
        for i in range(0, len(content), piece):
            yield content[i : i + piece]

    async with server:
        verdict = await scan.look(pieces(whole), lambda _: None, at_once=100, overlap=20)
        assert verdict.names == []
        assert verdict.parts == len(seen) > 5
        assert all(len(s) <= 100 for s in seen)
        for i in range(len(whole) - 19):
            assert any(whole[i : i + 20] in s for s in seen)
        assert scan.judge(verdict) == (None, "parts")
        for at in range(0, 200, 13):
            seen.clear()
            verdict = await scan.look(
                pieces(b"." * at + b"bad" + b"." * 200), lambda _: None, at_once=100, overlap=20
            )
            assert scan.judge(verdict)[0] == "virus"


def test_what_the_scanner_says() -> None:
    def judged(*names: str) -> Any:
        return scan.judge(scan.Verdict(list(names), 1))

    assert judged() == (None, "whole")
    assert judged("Heuristics.Encrypted.Zip") == (None, "locked")
    assert judged("Heuristics.Limits.Exceeded.MaxRecursion")[0] == "too_complex"
    assert judged("Heuristics.Encrypted.Zip", "Eicar-Test-Signature")[0] == "virus"
    assert judged("Heuristics.Broken.Media")[0] == "virus"


async def test_a_file_that_unpacks_without_end_is_blocked(world: World) -> None:
    org = await world.org("Bomb")
    file = await world.file(org, org.owner, "deep.zip", zipped("a.txt", b"a", deep=40))
    await world.scanned()
    refused = await link(org, org.owner, file, want=409)
    assert refused["reason"] == "too_complex"


async def test_programs_are_refused(world: World) -> None:
    org = await world.org("Programs")
    where = {"project_id": org.project["id"], "size": 10}
    for name in ("setup.exe", "Setup.EXE", "invoice.pdf.scr", "run.bat ", "a.cmd."):
        refused = await ask(
            org, org.owner, "/uploads", 422, method="POST", json=where | {"name": name}
        )
        assert refused["code"] == "program", name
    # Under another name it is told by what is in it
    file = await world.file(org, org.owner, "invoice.pdf", b"MZ\x90\x00" + b"\0" * 100)
    await world.scanned()
    assert (await link(org, org.owner, file, want=409))["reason"] == "program"
    good = await world.file(org, org.owner, "invoice.pdf", b"not much")
    await world.scanned()
    good = await ask(org, org.owner, f"/files/{good['id']}")
    refused = await ask(
        org, org.owner, f"/files/{good['id']}", 422, method="PATCH",
        json={"name": "invoice.exe"}, headers={"If-Match": f'"{good["version"]}"'},
    )  # fmt: skip
    assert refused["code"] == "program"


# --- uploading -----------------------------------------------------------------


async def test_an_upload_goes_on_where_it_stopped(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("Resume")
    five = 5 * 2**20
    monkeypatch.setattr(uploads, "PART", five)
    content = bytes(range(256)) * (2 * five // 256) + b"the end"
    start = {"project_id": org.project["id"], "name": "long.bin", "size": len(content)}
    first = await ask(org, org.owner, "/uploads", 201, method="POST", json=start)
    assert (first["parts"], first["arrived"], len(first["links"])) == (3, 0, 3)
    assert [p["size"] for p in first["links"]] == [five, five, 7]
    await world.send(first | {"links": first["links"][1:2]}, content)
    # Too short, as when the connection broke
    async with httpx.AsyncClient() as http:
        r = await http.put(first["links"][0]["url"], content=content[:100])
    assert r.status_code == 403
    path = f"/uploads/{first['id']}"
    missing = await ask(org, org.owner, f"{path}/complete", 409, method="POST")
    assert (missing["code"], missing["missing"]) == ("parts_missing", [1, 3])
    again = await ask(org, org.owner, path)
    assert (again["arrived"], [p["number"] for p in again["links"]]) == (1, [1, 3])
    await world.send(again, content)
    made = await ask(org, org.owner, f"{path}/complete", method="POST")
    # The answer got lost, so it is sent again
    assert await ask(org, org.owner, f"{path}/complete", method="POST") == made
    # What was checked cannot be replaced behind its back
    async with httpx.AsyncClient() as http:
        r = await http.put(first["links"][2]["url"], content=b"another")
    assert r.status_code >= 400
    await world.scanned()
    got = await saved((await link(org, org.owner, made))["url"])
    assert got.content == content
    assert got.headers["content-disposition"].startswith("attachment;")
    assert got.headers["content-type"] == "application/octet-stream"
    listed = await ask(org, org.owner, "/files", params={"project_id": org.project["id"]})
    assert sorted(f["name"] for f in listed["items"]) == ["Hidden plan.txt", "long.bin"]


async def test_sizes(world: World) -> None:
    org = await world.org("Sizes")
    where = {"project_id": org.project["id"], "name": "film.mov"}
    most = 5 * 2**30
    refused = await ask(
        org, org.owner, "/uploads", 413, method="POST", json=where | {"size": most + 1}
    )
    assert refused["code"] == "file_too_large"
    await ask(org, org.owner, "/uploads", 422, method="POST", json=where | {"size": 0})
    big = await ask(org, org.owner, "/uploads", 201, method="POST", json=where | {"size": most})
    assert big["parts"] * big["part_size"] >= most
    assert len(big["links"]) == uploads.AHEAD
    await ask(org, org.owner, f"/uploads/{big['id']}", 204, method="DELETE")
    await ask(org, org.owner, f"/uploads/{big['id']}", 404)


async def test_an_upload_ends_with_access(world: World) -> None:
    org = await world.org("Ended")
    ann = await world.join(org, project_role="contributor")
    start = {"project_id": org.project["id"], "name": "late.txt", "size": 4}
    upload = await ask(org, ann, "/uploads", 201, method="POST", json=start)
    await world.send(upload, b"late")
    await ask(
        org, org.owner, f"/projects/{org.project['id']}/members/{ann.id}", 204, method="DELETE",
        params={"kind": "user"},
    )  # fmt: skip
    for method, path in (("GET", ""), ("POST", "/complete")):
        await ask(org, ann, f"/uploads/{upload['id']}{path}", 404, method=method)


async def test_uploads_nobody_finished_are_erased(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Unfinished")
    key = key_of(org.id, UUID(org.upload["id"]))
    async with world.run.db.transaction(Module.FILE, org_id=org.id) as tx:
        handle = await tx.value(
            "UPDATE file.upload SET expires_at = now() - interval '1 minute'"
            " WHERE org_id = :org AND id = :id RETURNING handle",
            org=org.id, id=UUID(org.upload["id"]),
        )  # fmt: skip
    await ask(org, org.owner, f"/uploads/{org.upload['id']}", 404)
    # The finished one is only forgotten; its file stays
    assert await forget_uploads(relay_engine, world.run) >= 1
    while await erase(relay_engine, world.run):
        pass
    with pytest.raises(Missing):
        await world.run.storage.parts(key, handle)
    await link(org, org.owner, org.file)


# --- versions and the library --------------------------------------------------


async def test_versions(world: World) -> None:
    org = await world.org("Versions")
    ann = await world.join(org, project_role="contributor")
    file = await world.file(org, ann, "logo.txt", b"one")
    await world.scanned()
    await world.file(org, org.owner, "logo final.txt", b"two", file_id=file["id"])
    now = await ask(org, ann, f"/files/{file['id']}")
    # While the new one is checked, the one before it can be opened
    assert (now["name"], now["current"], now["latest"]["number"]) == ("logo.txt", 1, 2)
    await world.scanned()
    now = await ask(org, ann, f"/files/{file['id']}")
    assert (now["name"], now["current"]) == ("logo final.txt", 2)
    bad = await world.file(org, org.owner, "logo last.txt", SAMPLE, file_id=file["id"])
    await world.scanned()
    now = await ask(org, ann, f"/files/{file['id']}")
    assert (now["name"], now["current"], now["latest"]["state"]) == ("logo final.txt", 2, "blocked")
    assert bad["id"] == file["id"]
    listed = (await ask(org, ann, f"/files/{file['id']}/versions"))["items"]
    assert [(v["number"], v["name"]) for v in listed] == [
        (3, "logo last.txt"), (2, "logo final.txt"), (1, "logo.txt"),
    ]  # fmt: skip
    assert (await saved((await link(org, ann, file, 1))["url"])).content == b"one"
    assert (await saved((await link(org, ann, file, 2))["url"])).content == b"two"
    await link(org, ann, file, 9, want=404)
    # Someone else added to it, so its first writer alone cannot delete it any more
    await ask(org, ann, f"/files/{file['id']}", 403, method="DELETE")


async def test_one_library_and_a_task(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Library")
    lib = {"project_id": org.project["id"]}
    await world.file(org, org.owner, "Whole 100%.txt", b"all")
    await world.scanned()
    assert len((await ask(org, org.owner, "/files", params=lib))["items"]) == 2
    of_task = await ask(org, org.owner, "/files", params=lib | {"task_id": org.task["id"]})
    assert [(f["name"], f["task_title"]) for f in of_task["items"]] == [
        ("Hidden plan.txt", "First")
    ]
    for q, count in (("100%", 1), ("%", 1), ("PLAN", 1), ("_", 0), ("", 2)):
        found = await ask(org, org.owner, "/files", params=lib | {"q": q})
        assert len(found["items"]) == count, q
    page = await ask(org, org.owner, "/files", params=lib | {"limit": 1})
    rest = await ask(
        org, org.owner, "/files", params=lib | {"limit": 1, "cursor": page["next_cursor"]}
    )
    assert {page["items"][0]["name"], rest["items"][0]["name"]} == {
        "Whole 100%.txt", "Hidden plan.txt",
    }  # fmt: skip
    assert rest["next_cursor"] is None

    # It goes with its task to another project, and what was said about it too
    await say(org, org.owner, said("Too dark"), file_id=org.file["id"])
    other = await ask(
        org, org.owner, "/projects", 201, method="POST", json={"name": "Other", "code": "OTH"}
    )
    await ask(
        org, org.owner, f"/projects/{org.project['id']}/bulk-move", method="POST",
        json={"tasks": [{"id": org.task["id"], "version": org.task["version"]}],
              "to_project_id": other["id"]},
    )  # fmt: skip
    await catch_up(world, relay_engine, db, FilesOfTasks)
    await catch_up(world, relay_engine, db, ActivityFeed)
    there = await ask(org, org.owner, "/files", params={"project_id": other["id"]})
    assert [f["name"] for f in there["items"]] == ["Hidden plan.txt"]
    async with db.transaction(Module.COLLABORATION, org_id=org.id) as tx:
        at = await tx.value(
            "SELECT project_id FROM collaboration.comment WHERE org_id = :o AND about = 'file'",
            o=org.id,
        )
    assert str(at) == other["id"]


async def test_changing_and_deleting(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Changing")
    ann = await world.join(org, project_role="contributor")
    file = await world.file(org, ann, "notes.txt", b"notes")
    await world.scanned()
    path = f"/files/{file['id']}"
    now = await ask(org, ann, path)
    version = {"If-Match": f'"{now["version"]}"'}
    other = await new_task(org, title="Second")
    changed = await ask(
        org, ann, path, method="PATCH", headers=version,
        json={"name": "../a/notes \u202etxt.txt", "task_id": other["id"]},
    )  # fmt: skip
    assert (changed["name"], changed["task_title"]) == (".._a_notes txt.txt", "Second")
    late = await ask(org, ann, path, 412, method="PATCH", headers=version, json={"name": "b"})
    assert late["current"]["name"] == changed["name"]
    key = key_of(org.id, UUID(file["latest"]["id"]))
    assert await world.run.storage.size(key) == 5
    await ask(org, ann, path, 204, method="DELETE")
    await ask(org, ann, path, 404)
    await erase(relay_engine, world.run)
    assert await world.run.storage.size(key) is None
    assert "file.deleted" in [a for a, _ in await audited(world, org)]


async def test_a_receipt_is_only_for_some(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Receipts")
    ann, bob = [await world.join(org, project_role="contributor") for _ in range(2)]
    slip = await world.file(org, ann, "taxi.txt", b"30.00", purpose="receipt")
    await world.scanned()
    for who, want in ((ann, 200), (org.owner, 200), (bob, 404)):
        await link(org, who, slip, want=want)
        await ask(org, who, f"/files/{slip['id']}", want)
    listed = await ask(org, org.owner, "/files", params={"project_id": org.project["id"]})
    assert slip["id"] not in {f["id"] for f in listed["items"]}
    await say(org, org.owner, said("Hm"), 404, file_id=slip["id"])
    await catch_up(world, relay_engine, db, ActivityFeed)
    r = await ask(org, bob, f"/projects/{org.project['id']}/activity", params={"topic": "files"})
    # It names who uploaded it, though the check that made it ready was done by nobody
    assert [(h["kind"], h["title"], h["actor_id"]) for h in r["items"]] == [
        ("file.version.ready", "Hidden plan.txt", str(org.owner.id))
    ]


async def test_a_receipt_with_its_expense(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Expenses")
    ann, bob = [await world.join(org, project_role="contributor") for _ in range(2)]
    project = org.project["id"]
    await budget(org)
    slip = await world.file(org, ann, "taxi.txt", b"30.00", purpose="receipt")
    plain = await world.file(org, ann, "not a receipt.txt", b"30.00")
    await world.scanned()
    spent = {"project_id": project, "spent_on": "2026-03-10", "description": "Taxi",
             "amount_minor": 3000, "currency": "EUR"}  # fmt: skip

    async def pay(who: Person, receipt: Any, want: int = 201) -> Any:
        return await ask(
            org, who, "/expenses", want, method="POST", json=spent | {"receipt_id": receipt["id"]}
        )

    # Not someone else's, and not just any file
    assert (await pay(bob, slip, 422))["code"] == "unknown_receipt"
    assert (await pay(ann, plain, 422))["code"] == "unknown_receipt"
    paid = await pay(ann, slip)
    assert (await pay(ann, slip, 409))["code"] == "receipt_used"
    listed = await ask(org, org.owner, "/expenses", params={"project_id": project})
    assert listed["items"][0]["receipt"] == {
        "id": slip["id"], "name": "taxi.txt", "state": "ready", "number": 1,
    }  # fmt: skip
    path, version = f"/expenses/{paid['id']}", {"If-Match": '"1"'}
    await ask(org, org.owner, path, 403, method="PATCH", headers=version, json={"receipt_id": None})
    other = await world.file(org, ann, "right taxi.txt", b"31.00", purpose="receipt")
    await ask(org, ann, path, method="PATCH", headers=version, json={"receipt_id": other["id"]})
    # The one it replaced is gone, and with the expense the other goes
    await ask(org, ann, f"/files/{slip['id']}", 404)
    await ask(org, ann, f"/files/{other['id']}")
    await ask(org, ann, path, 204, method="DELETE")
    await ask(org, ann, f"/files/{other['id']}", 404)


async def test_an_archived_project_only_shows_its_files(world: World) -> None:
    org = await world.org("Archived")
    await ask(org, org.owner, f"/projects/{org.project['id']}/archive", method="POST")
    await link(org, org.owner, org.file)
    seen = await ask(org, org.owner, f"/files/{org.file['id']}")
    assert (seen["may_change"], seen["may_delete"]) == (False, False)
    for method, path, body in (
        ("POST", "/uploads", {"file_id": org.file["id"], "name": "a", "size": 1}),
        ("GET", f"/uploads/{org.upload['id']}", None),
        ("DELETE", f"/files/{org.file['id']}", None),
    ):
        refused = await ask(org, org.owner, path, 409, method=method, json=body)
        assert refused["code"] == "project_archived"


MANIFEST = """<?xml version="1.0"?><manifest:manifest
 xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"><manifest:file-entry
 manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 </manifest:manifest>"""
CELLS = """<?xml version="1.0"?><office:document-content
 xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet>
 <table:table table:name="A"><table:table-row><table:table-cell office:value-type="string">
 <text:p>Paint</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet>
 </office:body></office:document-content>"""


# --- previews ------------------------------------------------------------------


async def test_pictures_of_a_picture(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Pictures")
    file = await world.file(org, org.owner, "wall.png", png(3000, 1000))
    await world.scanned()
    assert (await ask(org, org.owner, f"/files/{file['id']}"))["latest"]["preview"] == "waiting"
    await drawn(world, relay_engine)
    found = (await ask(org, org.owner, f"/files/{file['id']}/versions/1/pictures"))["items"]
    assert [(p["width"], p["height"]) for p in found] == [(1600, 533)]
    got = await saved(found[0]["url"])
    assert got.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(got.content)) as image:
        assert (image.format, image.size) == ("WEBP", (1600, 533))


async def test_pictures_of_a_pdf_and_an_office_document(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Documents")
    sheet = io.BytesIO()
    with zipfile.ZipFile(sheet, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("META-INF/manifest.xml", MANIFEST)
        z.writestr("content.xml", CELLS)
    out = io.BytesIO()
    page = Image.new("RGB", (300, 400), "white")
    page.save(out, "PDF", save_all=True, append_images=[page, page])
    pdf = await world.file(org, org.owner, "book.pdf", out.getvalue())
    rich = await world.file(org, org.owner, "letter.rtf", rb"{\rtf1\ansi Dear Sir\par}")
    cells = await world.file(org, org.owner, "costs.ods", sheet.getvalue())
    broken = await world.file(org, org.owner, "torn.pdf", b"%PDF-1.7 and then nothing")
    await world.scanned()
    await drawn(world, relay_engine)
    counts = []
    for f in (pdf, rich, cells, broken):
        now = await ask(org, org.owner, f"/files/{f['id']}")
        shown = await ask(org, org.owner, f"/files/{f['id']}/versions/1/pictures")
        counts.append((now["latest"]["preview"], len(shown["items"])))
    assert counts == [("ready", 3), ("ready", 1), ("ready", 1), ("failed", 0)]
    # A preview that fails takes nothing away from the file
    await link(org, org.owner, broken)


# --- names and kinds -----------------------------------------------------------


@given(st.text(max_size=300))
def test_any_name_becomes_a_safe_one(name: str) -> None:
    try:
        clean = clean_name(name)
    except ValueError:
        return
    assert clean
    assert "/" not in clean
    assert "\\" not in clean
    assert clean.isprintable() or any(c.isspace() or not c.isprintable() for c in name)
    assert len(clean.encode()) <= 255
    assert clean_name(clean) == clean


def test_kinds() -> None:
    assert kind_of("a.txt", png()) == "image/png"
    assert kind_of("a.docx", b"PK\x03\x04") == "application/x-office"
    assert kind_of("a.zip", b"PK\x03\x04") == "application/zip"
    assert kind_of("a.svg", b"<svg>") == "application/octet-stream"
    assert is_program("a", b"\x7fELF\x02")
    assert not is_program("exe", b"")
