"""Reads the text of a document. Runs as a process of its own, see apart.py:

    python -I -m core.kit.read pdf|text <document >json

What comes out is only text, and it is still a stranger's: whoever shows it to a model must expect
instructions in it, also ones that no person would see on the page."""

import json
import re
import sys
import unicodedata

from core.kit.apart import shut_in

MOST_PAGES = 300
# Of a whole document. Many times what 300 full pages hold, and little enough to keep
MOST_LETTERS = 2_000_000


def _clean(text: str) -> str:
    # The PDF library marks a hyphen at the end of a line like this
    text = re.sub("[\x02\ufffe]", "-", text.replace("\r\n", "\n").replace("\r", "\n"))
    # Also half characters and zero bytes, which the database refuses
    return "".join(
        c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cs", "Cn")
    ).strip()


def _done(pages: list[str], more: bool) -> dict[str, object]:
    if not any(pages):
        # Of a scan there are only pictures
        return {"state": "no_text"}
    return {"state": "read", "pages": pages, "more": more}


def pdf(raw: bytes) -> dict[str, object]:
    import pypdfium2
    from pypdfium2 import raw as pdfium

    try:
        document = pypdfium2.PdfDocument(raw)
    except pypdfium2.PdfiumError as e:
        return {"state": "locked" if e.err_code == pdfium.FPDF_ERR_PASSWORD else "broken"}
    # Before any page: what was typed into a form is no text of the page until it is made one
    is_form = document.get_formtype() != pdfium.FORMTYPE_NONE
    if is_form:
        document.init_forms()
    pages: list[str] = []
    room = MOST_LETTERS
    for i in range(min(len(document), MOST_PAGES)):
        page = document[i]
        if is_form:
            page.flatten()
            page.close()
            page = document[i]
        words = _clean(page.get_textpage().get_text_bounded())
        page.close()
        if len(words) > room:
            pages.append(words[:room])
            return _done(pages, True)
        room -= len(words)
        # One without text stays, so the others keep their numbers
        pages.append(words)
    return _done(pages, len(document) > MOST_PAGES)


def text(raw: bytes) -> dict[str, object]:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        words = raw.decode("utf-16", errors="replace")
    elif b"\0" in raw:
        return {"state": "not_text"}
    else:
        try:
            words = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            # As older programs on Windows write
            words = raw.decode("cp1252", errors="replace")
    words = words.strip()
    return _done([_clean(words[:MOST_LETTERS])], len(words) > MOST_LETTERS)


def _load() -> None:
    """All that the above may need, because nothing can be loaded later."""
    import codecs

    import pypdfium2  # noqa: F401

    for name in ("utf-8-sig", "utf-16", "utf-16-le", "cp1252"):
        codecs.lookup(name)


def main() -> None:
    _load()
    shut_in()
    raw = sys.stdin.buffer.read()
    found = {"pdf": pdf, "text": text}[sys.argv[1]](raw)
    sys.stdout.buffer.write(json.dumps(found).encode())


if __name__ == "__main__":
    main()
