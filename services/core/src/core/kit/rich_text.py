"""Rich text is kept as a tree of known parts, never as HTML, so it cannot carry a script.

What arrives is not trusted: the tree is built again from the parts listed here, and anything
else is refused.
"""

from collections.abc import Callable
from typing import Annotated, Any
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import AfterValidator

MAX_TEXT = 50_000
MAX_PARTS = 5_000
MAX_DEPTH = 20

_BLOCKS = {
    "paragraph", "heading", "bulletList", "orderedList", "blockquote", "codeBlock",
    "horizontalRule",
}  # fmt: skip
_INLINE = {"text", "hardBreak", "mention"}
# Part -> the parts it may hold, and whether it needs at least one
_HOLDS: dict[str, tuple[set[str], bool]] = {
    "doc": (_BLOCKS, True),
    "paragraph": (_INLINE, False),
    "heading": (_INLINE, False),
    "bulletList": ({"listItem"}, True),
    "orderedList": ({"listItem"}, True),
    "listItem": (_BLOCKS, True),
    "blockquote": (_BLOCKS, True),
    "codeBlock": ({"text"}, False),
    "horizontalRule": (set(), False),
    "hardBreak": (set(), False),
    "mention": (set(), False),
}


def _whole(low: int, high: int) -> Callable[[Any], bool]:
    return lambda v: type(v) is int and low <= v <= high


def safe_link(href: Any) -> bool:
    if not isinstance(href, str) or not 1 <= len(href) <= 2000:
        return False
    # Browsers skip these inside an address, which would hide what it really is
    if any(c.isspace() or not c.isprintable() for c in href):
        return False
    try:
        parts = urlsplit(href)
    except ValueError:
        return False
    if parts.scheme in ("http", "https"):
        return bool(parts.hostname)
    return parts.scheme == "mailto" and "@" in parts.path


def _is_id(v: Any) -> bool:
    try:
        # In one spelling only, so an id is found again by comparing texts
        return isinstance(v, str) and str(UUID(v)) == v
    except ValueError:
        return False


_ATTRS: dict[str, dict[str, Callable[[Any], bool]]] = {
    "heading": {"level": _whole(1, 3)},
    "orderedList": {"start": _whole(0, 1_000_000)},
    "link": {"href": safe_link},
    # Never the name: it can change, and nobody checked it
    "mention": {"kind": lambda v: v in ("user", "team"), "id": _is_id},
}
_NEEDED = {"heading": ("level",), "link": ("href",), "mention": ("kind", "id")}
_MARKS = {"bold", "italic", "strike", "code", "link"}


def _attrs(kind: str, given: Any) -> dict[str, Any]:
    if given is not None and not isinstance(given, dict):
        raise ValueError("attrs must be an object")
    known, out = _ATTRS.get(kind, {}), {}
    for name, value in (given or {}).items():
        if value is None:
            continue
        if name not in known or not known[name](value):
            raise ValueError(f"{kind} does not allow this {str(name)[:20]}")
        out[name] = value
    if missing := [n for n in _NEEDED.get(kind, ()) if n not in out]:
        raise ValueError(f"{kind} needs {missing[0]}")
    return {"attrs": out} if out else {}


class _Builder:
    def __init__(self, *, mentions: bool) -> None:
        self.parts = self.length = 0
        self.mentions = mentions

    def text(self, node: dict[str, Any], *, plain: bool) -> dict[str, Any]:
        said = node.get("text")
        if not isinstance(said, str) or not said:
            raise ValueError("text cannot be empty")
        # Half a character (a lone surrogate) cannot be saved either
        if "\0" in said or any("\ud800" <= c <= "\udfff" for c in said):
            raise ValueError("text holds a character that cannot be saved")
        self.length += len(said)
        if self.length > MAX_TEXT:
            raise ValueError(f"at most {MAX_TEXT} characters")
        marks = node.get("marks") or []
        if not isinstance(marks, list) or (marks and plain):
            raise ValueError("marks are not allowed here")
        out: dict[str, dict[str, Any]] = {}
        for m in marks:
            kind = m.get("type") if isinstance(m, dict) else None
            if not isinstance(kind, str) or kind not in _MARKS or kind in out:
                raise ValueError("unknown or repeated mark")
            if m.keys() - {"type", "attrs"}:
                raise ValueError("unknown part of a mark")
            out[kind] = {"type": kind, **_attrs(kind, m.get("attrs"))}
        made: dict[str, Any] = {"type": "text", "text": said}
        return made | ({"marks": list(out.values())} if out else {})

    def node(self, node: Any, allowed: set[str], depth: int, *, plain: bool = False) -> Any:
        kind = node.get("type") if isinstance(node, dict) else None
        if (
            not isinstance(kind, str)
            or kind not in allowed
            or (kind == "mention" and not self.mentions)
        ):
            raise ValueError("unknown part, or a part in the wrong place")
        self.parts += 1
        if self.parts > MAX_PARTS or depth > MAX_DEPTH:
            raise ValueError("too many parts, or too deep")
        if kind == "text":
            if node.keys() - {"type", "text", "marks"}:
                raise ValueError("unknown part of a text")
            return self.text(node, plain=plain)
        if node.keys() - {"type", "attrs", "content"}:
            raise ValueError(f"unknown part of {kind}")
        if kind == "mention":
            # Counts as written, so a comment can be nothing but a name
            self.length += 1
        inside, needed = _HOLDS[kind]
        content = node.get("content") or []
        if not isinstance(content, list) or (needed and not content):
            raise ValueError(f"{kind} needs content")
        made = [self.node(c, inside, depth + 1, plain=kind == "codeBlock") for c in content]
        out = {"type": kind, **_attrs(kind, node.get("attrs"))}
        return out | ({"content": made} if made else {})


def clean(doc: dict[str, Any] | None, *, mentions: bool = False) -> dict[str, Any] | None:
    """The same document from known parts only. None when nothing is written in it."""
    if doc is None:
        return None
    builder = _Builder(mentions=mentions)
    made: dict[str, Any] = builder.node(doc, {"doc"}, 0)
    return made if builder.length else None


def _said(doc: dict[str, Any]) -> dict[str, Any]:
    made = clean(doc, mentions=True)
    if made is None:
        raise ValueError("write something first")
    return made


# With people and teams in it, and never empty
Message = Annotated[dict[str, Any], AfterValidator(_said)]


def mentioned(doc: dict[str, Any]) -> list[tuple[str, UUID]]:
    """Kind and id of everyone named in it, once each, in order."""
    found: dict[tuple[str, UUID], None] = {}

    def walk(node: dict[str, Any]) -> None:
        if node["type"] == "mention":
            found[node["attrs"]["kind"], UUID(node["attrs"]["id"])] = None
        for child in node.get("content", ()):
            walk(child)

    walk(doc)
    return list(found)


RichText = Annotated[dict[str, Any] | None, AfterValidator(clean)]


_LINES = frozenset({"paragraph", "heading", "codeBlock", "horizontalRule", "hardBreak"})


def plain(doc: dict[str, Any] | None) -> str:
    """Only the words, a line for each paragraph, for files that hold no formatting."""
    parts: list[str] = []

    def walk(node: dict[str, Any]) -> None:
        parts.append(node.get("text", ""))
        for child in node.get("content", ()):
            walk(child)
        if node["type"] in _LINES:
            parts.append("\n")

    if doc:
        walk(doc)
    return "".join(parts).strip()
