"""The text of files: what is read, what is said when nothing can be, and how long it is kept."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid7

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from core.file import reading
from core.file.kinds import read_as
from core.file.office import Refused
from core.file.public import FileText, text_of
from core.file.reading import read_next
from core.kit import read as reader
from core.kit.config import settings
from core.kit.db import Module
from core.kit.errors import Problem
from core.kit.reading import read
from tests.documents import docx, form, locked_odt, locked_pdf, pdf, scan
from tests.test_files import SAMPLE, ask, png, zipped
from tests.world import Org, World


async def asked(world: World, org: Org, file: Any, number: int = 1) -> FileText:
    return await text_of(world.run, org.id, UUID(file["id"]), number)


async def texts(
    world: World, relay: AsyncEngine, org: Org, **documents: bytes
) -> dict[str, FileText]:
    """What is in each of them. `a_txt` is called a.txt."""
    named = {n: n.replace("_", ".") for n in documents}
    files = {n: await world.file(org, org.owner, named[n], raw) for n, raw in documents.items()}
    await world.scanned()
    for f in files.values():
        await asked(world, org, f)
    while await read_next(relay, world.run):
        pass
    return {n: await asked(world, org, f) for n, f in files.items()}


def rows(statement: str, **values: Any) -> Any:
    """As someone whom no rule holds back."""
    engine = create_engine(settings().owner_database_url)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE file.reading NO FORCE ROW LEVEL SECURITY"))
        found = conn.execute(text(statement), values)
        out = found.all() if found.returns_rows else None
        conn.execute(text("ALTER TABLE file.reading FORCE ROW LEVEL SECURITY"))
    engine.dispose()
    return out


@pytest.fixture(autouse=True)
def _nothing_waits() -> Iterator[None]:
    """Of another test."""
    yield
    rows("DELETE FROM file.reading WHERE state = 'waiting'")


# --- what is read ----------------------------------------------------------------


async def test_each_kind_of_document_gives_the_right_answer(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Reading")
    found = await texts(
        world, relay_engine, org,
        brief_pdf=pdf("Zoë's brief\nFive signs", "Due in May"),
        brief_docx=docx("Zoë's brief — 5 €", "Due in May"),
        letter_rtf=rb"{\rtf1\ansi Dear Sir\par}",
        notes_txt="Zoë's notes".encode(),
        scan_pdf=scan(),
        locked_pdf=await locked_pdf(),
        locked_odt=locked_odt(),
        torn_pdf=b"%PDF-1.7 and then nothing",
        torn_docx=docx("Torn")[:200],
    )  # fmt: skip
    assert {n: f.state for n, f in found.items()} == {
        "brief_pdf": "read", "brief_docx": "read", "letter_rtf": "read", "notes_txt": "read",
        "scan_pdf": "no_text", "locked_pdf": "locked", "locked_odt": "locked",
        "torn_pdf": "broken", "torn_docx": "broken",
    }  # fmt: skip
    assert {n: f.pages for n, f in found.items() if f.pages} == {
        "brief_pdf": ["Zoë's brief\nFive signs", "Due in May"],
        "brief_docx": ["Zoë's brief — 5 €\nDue in May"],
        "letter_rtf": ["Dear Sir"],
        "notes_txt": ["Zoë's notes"],
    }
    assert not any(f.more for f in found.values())


async def test_pages_keep_their_numbers_and_forms_what_was_typed(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Forms")
    found = await texts(
        world, relay_engine, org,
        mixed_pdf=pdf("First", "", "Third"), form_pdf=form("Name of project:", "Harbor bridge"),
    )  # fmt: skip
    assert found["mixed_pdf"].pages == ["First", "", "Third"]
    [page] = found["form_pdf"].pages
    assert "Name of project:" in page
    assert "Harbor bridge" in page


async def test_a_long_document_says_that_it_goes_on(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Long")
    pages = [f"Page {i}" for i in range(1, 302)]
    found = await texts(
        world, relay_engine, org,
        just_pdf=pdf(*pages[:300]), long_pdf=pdf(*pages),
        long_docx=docx(*["word " * 100] * 3000),
    )  # fmt: skip
    assert [(len(f.pages), f.more) for f in found.values()] == [
        (300, False), (300, True), (300, True),
    ]  # fmt: skip
    assert found["long_pdf"].pages[299] == "Page 300"


def test_plain_text_however_it_was_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    for saved in ("utf-8", "utf-8-sig", "utf-16", "cp1252"):
        assert reader.text("Zoë: 5 €\r\nbrief".encode(saved)) == {
            "state": "read", "pages": ["Zoë: 5 €\nbrief"], "more": False,
        }  # fmt: skip
    assert reader.text(b"\x89PNG\0\0")["state"] == "not_text"
    assert reader.text(b" \n ")["state"] == "no_text"
    monkeypatch.setattr(reader, "MOST_LETTERS", 5)
    assert reader.text(b"123456") == {"state": "read", "pages": ["12345"], "more": True}
    assert reader.pdf(pdf("123", "456", "789")) == {
        "state": "read", "pages": ["123", "45"], "more": True,
    }  # fmt: skip


@given(st.binary(max_size=300))
def test_what_is_read_can_always_be_kept(raw: bytes) -> None:
    for page in reader.text(raw).get("pages", ()):  # type: ignore[attr-defined]
        assert "\0" not in page
        page.encode()


def test_what_has_text_at_all() -> None:
    other = "application/octet-stream"
    assert read_as("BMW.txt", "image/bmp", 9) == "text"
    assert read_as("a.csv", other, 9) == "text"
    assert read_as("a.docx", "application/x-office", 9) == "office"
    assert read_as("a.pdf", "application/pdf", 2**40) == "too_large"
    for name, kind in (("a.png", "image/png"), ("a.zip", "application/zip"), ("a.dwg", other)):
        assert read_as(name, kind, 2**40) == "not_text"


# --- who gets it, and when ---------------------------------------------------------


async def test_nothing_is_read_before_it_was_checked(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Unchecked")
    file = await world.file(org, org.owner, "brief.txt", SAMPLE)
    for code in ("still_checking", "file_blocked"):
        with pytest.raises(Problem) as e:
            await asked(world, org, file)
        assert e.value.code == code
        await world.scanned()
    assert rows("SELECT FROM file.reading WHERE org_id = :o", o=org.id) == []


async def test_only_of_a_file_in_the_library_there(world: World) -> None:
    org = await world.org("Library")
    file = await world.file(org, org.owner, "a.txt", b"Words")
    receipt = await world.file(org, org.owner, "b.txt", b"Words", purpose="receipt")
    await world.scanned()
    for where, id, number in (
        (org.id, receipt["id"], 1), (org.id, file["id"], 2), (org.id, uuid7(), 1),
        (world.b.id, file["id"], 1),
    ):  # fmt: skip
        with pytest.raises(Problem) as e:
            await text_of(world.run, where, UUID(str(id)), number)
        assert e.value.status == 404


async def test_pictures_and_archives_need_no_reading(world: World) -> None:
    org = await world.org("Pictures only")
    picture = await world.file(org, org.owner, "wall.png", png())
    archive = await world.file(org, org.owner, "all.zip", zipped("a.txt", b"Words"))
    await world.scanned()
    assert [(await asked(world, org, f)).state for f in (picture, archive)] == ["not_text"] * 2
    assert rows("SELECT FROM file.reading WHERE org_id = :o", o=org.id) == []


async def test_it_is_read_once_and_goes_with_its_version(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Once")
    file = await world.file(org, org.owner, "a.txt", b"First words")
    await world.scanned()
    # Nobody asked, so nothing is read
    assert await read_next(relay_engine, world.run) == 0
    assert (await asked(world, org, file)).state == "waiting"
    assert (await asked(world, org, file)).state == "waiting"
    assert await read_next(relay_engine, world.run) == 1
    assert await read_next(relay_engine, world.run) == 0
    await world.file(org, org.owner, "a.txt", b"Second words", file_id=file["id"])
    await world.scanned()
    assert (await asked(world, org, file, 2)).state == "waiting"
    assert await read_next(relay_engine, world.run) == 1
    assert [(await asked(world, org, file, n)).pages for n in (1, 2)] == [
        ["First words"], ["Second words"],
    ]  # fmt: skip
    # The job sees which wait, over all organizations. What is written in them it does not
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with relay_engine.connect() as conn:
            await conn.execute(text("SELECT pages FROM file.reading"))
    await ask(org, org.owner, f"/files/{file['id']}", 204, method="DELETE")
    assert rows("SELECT FROM file.reading WHERE org_id = :o", o=org.id) == []


async def test_one_that_is_deleted_while_it_is_read(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("Meanwhile")
    file = await world.file(org, org.owner, "a.txt", b"Words")
    await world.scanned()
    await asked(world, org, file)

    async def slow(*args: Any, **more: Any) -> Any:
        await ask(org, org.owner, f"/files/{file['id']}", 204, method="DELETE")
        return await read(*args, **more)

    monkeypatch.setattr(reading, "read", slow)
    assert await read_next(relay_engine, world.run) == 1
    assert rows("SELECT FROM file.reading WHERE org_id = :o", o=org.id) == []


# --- when it does not work -----------------------------------------------------------


async def test_without_the_converter_it_is_tried_again(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("No converter")
    file = await world.file(org, org.owner, "a.docx", docx("Words"))
    await world.scanned()
    await asked(world, org, file)
    monkeypatch.setattr(settings(), "office_url", "http://127.0.0.1:1")
    for state in ("waiting", "waiting", "trouble"):
        assert await read_next(relay_engine, world.run) == 1
        assert (await asked(world, org, file)).state == state
        assert await read_next(relay_engine, world.run) == 0
        rows("UPDATE file.reading SET next_try = now() WHERE org_id = :o", o=org.id)
    monkeypatch.undo()
    # It stays said for a while, so whoever waits for an end gets one. Then it can be asked again
    rows("UPDATE file.reading SET ended_at = now() - interval '11 min' WHERE org_id = :o", o=org.id)
    assert (await asked(world, org, file)).state == "waiting"
    assert await read_next(relay_engine, world.run) == 1
    assert (await asked(world, org, file)).pages == ["Words"]


async def test_the_virus_check_knows_of_old_formats_that_are_locked(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(*_: Any, **__: Any) -> bytes:
        raise Refused("400 could not read it", locked=False)

    monkeypatch.setattr(reading, "as_pdf", refuse)
    org = await world.org("Old formats")
    files = [await world.file(org, org.owner, f"{n}.docx", docx(n)) for n in "ab"]
    await world.scanned()
    async with world.run.db.transaction(Module.FILE, org_id=org.id) as tx:
        await tx.run(
            "UPDATE file.version SET checked = 'locked' WHERE org_id = :o AND file_id = :f",
            o=org.id, f=UUID(files[0]["id"]),
        )  # fmt: skip
    for f in files:
        await asked(world, org, f)
    while await read_next(relay_engine, world.run):
        pass
    assert [(await asked(world, org, f)).state for f in files] == ["locked", "broken"]


async def test_one_that_takes_too_long_is_given_up() -> None:
    assert (await read("pdf", pdf("Words"), seconds=0.001)).state == "broken"
