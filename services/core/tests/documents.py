"""Small documents, made here so that what is in them can be read here."""

import base64
import hashlib
import io
import os
import zipfile
import zlib
from collections.abc import Sequence

import httpx
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image

from core.kit.config import settings

_FONT = b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"


def _stream(content: bytes, more: bytes = b"") -> bytes:
    return b"<<%s/Length %d>>\nstream\n%s\nendstream" % (more, len(content), content)


def _pdf(objects: Sequence[bytes]) -> bytes:
    out, at = bytearray(b"%PDF-1.7\n"), []
    for i, o in enumerate(objects, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    begins, count = len(out), len(objects) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % count
    out += b"".join(b"%010d 00000 n \n" % a for a in at)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (count, begins)
    return bytes(out)


def pdf(*pages: str) -> bytes:
    """One without words is like a scanned page."""
    kids = b" ".join(b"%d 0 R" % (4 + 2 * i) for i in range(len(pages)))
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[%s]/Count %d>>" % (kids, len(pages)),
        _FONT,
    ]
    for i, words in enumerate(pages):
        lines = b" T* ".join(b"(%s) Tj" % w.encode("cp1252") for w in words.split("\n") if w)
        objects += [
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 500 500]/Contents %d 0 R"
            b"/Resources<</Font<</F1 3 0 R>>>>>>" % (5 + 2 * i),
            _stream(b"BT /F1 12 Tf 15 TL 20 450 Td %s ET" % lines if lines else b""),
        ]
    return _pdf(objects)


def form(label: str, filled: str) -> bytes:
    """What was typed into a field is not part of the page."""
    font = b"/Resources<</Font<</F1 5 0 R>>>>"
    return _pdf([
        b"<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[6 0 R]/DA(/F1 12 Tf)>>>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Annots[6 0 R]%s>>" % font,
        _stream(b"BT /F1 12 Tf 10 150 Td (%s) Tj ET" % label.encode()),
        _FONT,
        b"<</Type/Annot/Subtype/Widget/FT/Tx/T(a)/V(%s)/Rect[10 100 210 120]/F 4/P 3 0 R"
        b"/AP<</N 7 0 R>>>>" % filled.encode(),
        _stream(
            b"/Tx BMC q BT /F1 12 Tf 2 4 Td (%s) Tj ET Q EMC" % filled.encode(),
            b"/Type/XObject/Subtype/Form/BBox[0 0 200 20]%s" % font,
        ),
    ])  # fmt: skip


def scan(pages: int = 2) -> bytes:
    page, out = Image.new("RGB", (300, 400), "white"), io.BytesIO()
    page.save(out, "PDF", save_all=True, append_images=[page] * (pages - 1))
    return out.getvalue()


def docx(*paragraphs: str) -> bytes:
    kinds = "http://schemas.openxmlformats.org/package/2006/content-types"
    links = "http://schemas.openxmlformats.org/package/2006/relationships"
    office = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    ties = "application/vnd.openxmlformats-package.relationships+xml"
    main = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    words = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            f'<Types xmlns="{kinds}"><Default Extension="rels" ContentType="{ties}"/>'
            f'<Override PartName="/word/document.xml" ContentType="{office}"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{links}"><Relationship Id="a" Type="{main}"'
            ' Target="word/document.xml"/></Relationships>',
        )
        z.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{words}"><w:body>{body}</w:body></w:document>',
        )
    return out.getvalue()


async def locked_pdf() -> bytes:
    """The converter can lock what it makes."""
    async with httpx.AsyncClient(timeout=60) as http:
        r = await http.post(
            f"{settings().office_url}/forms/libreoffice/convert",
            files={"files": ("a.docx", docx("Behind a password"))},
            data={"stages": '[{"op":"encrypt","userPassword":"a","ownerPassword":"b"}]'},
        )
    assert r.status_code == 200, r.text
    return r.content


def locked_odt(words: str = "Behind a password", password: bytes = b"secret") -> bytes:
    """As OpenDocument 1.2 says to lock one."""
    names = "urn:oasis:names:tc:opendocument:xmlns"
    content = (
        f'<office:document-content xmlns:office="{names}:office:1.0" xmlns:text="{names}:text:1.0"'
        ' office:version="1.2"><office:body><office:text>'
        f"<text:p>{words}</text:p></office:text></office:body></office:document-content>"
    ).encode()
    squeeze = zlib.compressobj(9, zlib.DEFLATED, -15)
    small = squeeze.compress(content) + squeeze.flush()
    salt, start = os.urandom(16), os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha1", hashlib.sha256(password).digest(), salt, 1024, 32)
    fill = 16 - len(small) % 16
    lock = Cipher(algorithms.AES(key), modes.CBC(start)).encryptor()
    body = lock.update(small + bytes(fill - 1) + bytes([fill])) + lock.finalize()

    def b64(raw: bytes) -> str:
        return base64.b64encode(raw).decode()

    check = b64(hashlib.sha256(small[:1024]).digest())
    manifest = f"""<?xml version="1.0"?>
<m:manifest xmlns:m="{names}:manifest:1.0" m:version="1.2">
<m:file-entry m:full-path="/" m:version="1.2"
 m:media-type="application/vnd.oasis.opendocument.text"/>
<m:file-entry m:full-path="content.xml" m:media-type="text/xml" m:size="{len(content)}">
<m:encryption-data m:checksum-type="{names}:manifest:1.0#sha256-1k" m:checksum="{check}">
<m:algorithm m:algorithm-name="http://www.w3.org/2001/04/xmlenc#aes256-cbc"
 m:initialisation-vector="{b64(start)}"/>
<m:key-derivation m:key-derivation-name="PBKDF2" m:key-size="32" m:iteration-count="1024"
 m:salt="{b64(salt)}"/>
<m:start-key-generation m:key-size="32"
 m:start-key-generation-name="http://www.w3.org/2000/09/xmldsig#sha256"/>
</m:encryption-data></m:file-entry></m:manifest>"""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", body)
        z.writestr("META-INF/manifest.xml", manifest)
    return out.getvalue()
