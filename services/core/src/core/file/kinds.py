"""Which names are accepted, and what a file is by what is in it."""

import re
import unicodedata
from typing import Literal

# Run by opening them, on one system or another. A signature check would not make them safe to pass
# around, and nobody plans a project with them. In an archive they are looked at by the scanner
PROGRAMS = frozenset(
    re.split(
        " ",
        "exe com scr pif msi msp msix appx bat cmd ps1 psm1 vbs vbe wsf wsh hta cpl lnk reg inf jar"
        " scf url chm iso img vhd vhdx dmg pkg app apk deb rpm run",
    )
)
_PROGRAM_STARTS = (
    b"MZ",
    b"\x7fELF",
    b"\xcf\xfa\xed\xfe",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xca\xfe\xba\xbe",
)
# The first bytes that tell a kind apart
HEAD = 4096

Drawn = Literal["picture", "pdf", "office"]
ReadAs = Literal["pdf", "office", "text", "not_text", "too_large"]
_TEXT = frozenset(re.split(" ", "txt text md markdown csv tsv log"))
# Larger ones would take too much memory
_MOST = 100 * 2**20
_OFFICE = frozenset(re.split(" ", "docx doc docm odt rtf xlsx xls xlsm ods pptx ppt pptm odp"))


def ending(name: str) -> str:
    return name.rpartition(".")[2].lower() if "." in name else ""


def clean_name(name: str) -> str:
    """As it was called, without what would let it pose as something else or leave its folder."""
    name = unicodedata.normalize("NFC", name)
    # Control and format characters: some turn the reading direction, so "gpj.exe" reads "exe.jpg"
    name = "".join(c for c in name if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp"))
    name = re.sub(r"[/\\]", "_", name).strip().rstrip(".").strip()
    if not name or not name.strip("."):
        raise ValueError("needs a name")
    if len(name.encode()) > 255:
        raise ValueError("is too long, at most 255 letters")
    return name


def is_program(name: str, head: bytes = b"") -> bool:
    return ending(name) in PROGRAMS or head.startswith(_PROGRAM_STARTS)


def kind_of(name: str, head: bytes) -> str:
    """A media type, for showing what it is. Downloads never use it."""
    for start, kind in (
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"GIF8", "image/gif"),
        (b"BM", "image/bmp"),
        (b"II*\x00", "image/tiff"),
        (b"MM\x00*", "image/tiff"),
        (b"{\\rtf", "application/rtf"),
    ):
        if head.startswith(start):
            return kind
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    # Readers accept some bytes before it
    if b"%PDF-" in head[:1024]:
        return "application/pdf"
    if head.startswith(b"PK\x03\x04") or head.startswith(b"\xd0\xcf\x11\xe0"):
        return "application/x-office" if ending(name) in _OFFICE else "application/zip"
    return "application/octet-stream"


def drawn_as(kind: str, size: int) -> Drawn | None:
    """How its preview is made, if it gets one."""
    if size > _MOST:
        return None
    if kind.startswith("image/"):
        return "picture"
    if kind == "application/pdf":
        return "pdf"
    return "office" if kind in ("application/x-office", "application/rtf") else None


def read_as(name: str, kind: str, size: int) -> ReadAs:
    """How its text is read, if it is one that has any."""
    # Text has no mark of its own, and can begin like something else: "BMW" like a picture
    as_text = ending(name) in _TEXT
    how = "text" if as_text else drawn_as(kind, 0)
    if how is None or how == "picture":
        return "not_text"
    return "too_large" if size > _MOST else how
