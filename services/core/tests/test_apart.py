"""The process that opens strangers' files: what it can still do, and what it no longer can."""

import io
import pickle
import subprocess
import sys

import pytest
from PIL import Image, ImageCms

from core.kit.drawing import draw
from tests import taken_over
from tests.documents import form, pdf, scan

linux = pytest.mark.skipif(sys.platform != "linux", reason="macOS has no such filter")


@linux
def test_the_attempts_work_where_nothing_stops_them() -> None:
    assert taken_over.managed("read", "pdf", free=True) == list(taken_over._tries())


@linux
@pytest.mark.parametrize(("module", "how"), taken_over.WAYS)
def test_whoever_takes_it_over_gets_no_keys_and_no_network(module: str, how: str) -> None:
    assert taken_over.managed(module, how) == []


def saved(kind: str, mode: str = "RGB", **more: object) -> bytes:
    out = io.BytesIO()
    image = Image.linear_gradient("L").convert("RGB")
    if mode == "LAB":
        to = ImageCms.createProfile("LAB")
        turned = ImageCms.profileToProfile(
            image, ImageCms.createProfile("sRGB"), to, outputMode="LAB"
        )
        assert turned is not None
        image = turned
    image.convert(mode).save(out, kind, **more)
    return out.getvalue()


def turned() -> bytes:
    """As a phone does it: the picture lies on its side, and a note says so."""
    exif = Image.Exif()
    exif[0x0112] = 6
    return saved("JPEG", exif=exif)


# Each takes another way through the library
PICTURES = {
    "png": saved("PNG"),
    "png with few colours": saved("PNG", "P", transparency=0),
    "png in grey": saved("PNG", "LA"),
    "jpeg": saved("JPEG"),
    "jpeg for print": saved("JPEG", "CMYK"),
    "jpeg on its side": turned(),
    "two jpegs in one": saved("MPO", save_all=True, append_images=[Image.new("RGB", (256, 256))]),
    "gif": saved("GIF", "P", transparency=0),
    "bmp": saved("BMP"),
    "tiff": saved("TIFF"),
    "tiff, lzw": saved("TIFF", compression="tiff_lzw"),
    "tiff, jpeg": saved("TIFF", compression="jpeg"),
    "tiff, fax": saved("TIFF", "1", compression="group4"),
    "tiff, lab": saved("TIFF", "LAB"),
    "webp": saved("WEBP"),
    "avif": saved("AVIF"),
}


@pytest.mark.parametrize("name", PICTURES)
async def test_each_kind_of_picture_is_still_drawn(name: str) -> None:
    ((image, width, height),) = await draw("picture", PICTURES[name], seconds=60)
    assert (width, height) == (256, 256)
    with Image.open(io.BytesIO(image)) as drawn:
        drawn.load()
        assert drawn.format == "WEBP"


def test_nothing_is_loaded_after_the_document_was_opened() -> None:
    """On Linux it could not be. This also says so on macOS, and which it was."""
    code = """if True:
        import pickle, sys
        from core.kit import draw, read
        pictures, documents, texts = pickle.load(sys.stdin.buffer)
        def later(module, *work):
            module._load()
            before = set(sys.modules)
            for how, raws in work:
                for raw in raws:
                    how(raw)
            return sorted(set(sys.modules) - before)
        print(later(read, (read.pdf, documents), (read.text, texts)))
        print(later(draw, (draw.picture, pictures), (draw.face, pictures), (draw.pdf, documents)))
    """
    texts = ["Zoë".encode(), "Zoë".encode("utf-16"), "Zoë".encode("cp1252"), b"\xef\xbb\xbfa"]
    documents = [pdf("Words"), scan(), form("Name", "Zoe")]
    done = subprocess.run(
        [sys.executable, "-I", "-c", code],
        input=pickle.dumps((list(PICTURES.values()), documents, texts)),
        capture_output=True, check=True,
    )  # fmt: skip
    assert done.stdout.decode().split("\n") == ["[]", "[]", ""]
