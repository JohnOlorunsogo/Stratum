"""Draws a document as pictures. Runs as a process of its own:

    python -I -m core.kit.draw pdf|picture|face <document >pictures

It reads what strangers made, so it gets no settings, no keys, little memory and little time. Only
pictures come out of it. Imports nothing of the app."""

import contextlib
import io
import json
import sys
import warnings

MOST_PAGES = 20
# Enough for a sharp page on a large screen
WIDTH, HEIGHT = 1600, 2200
# A person's picture is a small square. This is sharp at the largest it is shown
FACE = 192


def _limit() -> None:
    import resource

    def lower(what: int, to: int) -> None:
        # macOS refuses some of them. Hosted runs are on Linux
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(what, (to, to))

    lower(resource.RLIMIT_AS, 2 * 2**30)
    lower(resource.RLIMIT_CPU, 60)
    lower(resource.RLIMIT_CORE, 0)
    # It writes no file at all
    lower(resource.RLIMIT_FSIZE, 0)


def _saved(image: object, *, square: int | None = None) -> tuple[bytes, int, int]:
    from PIL import Image, ImageOps

    assert isinstance(image, Image.Image)  # noqa: S101
    image = ImageOps.exif_transpose(image)
    if square:
        # Its middle
        image = ImageOps.fit(image.convert("RGBA"), (square, square))
    image.thumbnail((WIDTH, HEIGHT))
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "transparency" in image.info else "RGB")
    # A new one, so nothing the original carried along comes with it, such as where it was taken
    clean = Image.new(image.mode, image.size)
    clean.paste(image)
    out = io.BytesIO()
    clean.save(out, "WEBP", quality=82)
    return out.getvalue(), *clean.size


def picture(raw: bytes, *, square: int | None = None) -> list[tuple[bytes, int, int]]:
    from PIL import Image

    warnings.simplefilter("error", Image.DecompressionBombWarning)
    kinds = ("PNG", "JPEG", "GIF", "BMP", "TIFF", "WEBP", "AVIF")
    with Image.open(io.BytesIO(raw), formats=kinds) as image:
        image.draft("RGB", (WIDTH, HEIGHT))
        image.load()
        return [_saved(image, square=square)]


def face(raw: bytes) -> list[tuple[bytes, int, int]]:
    return picture(raw, square=FACE)


def pdf(raw: bytes) -> list[tuple[bytes, int, int]]:
    import pypdfium2

    document = pypdfium2.PdfDocument(raw)
    out = []
    for i in range(min(len(document), MOST_PAGES)):
        page = document[i]
        width, height = page.get_size()
        scale = min(WIDTH / max(width, 1), HEIGHT / max(height, 1), 4)
        out.append(_saved(page.render(scale=scale).to_pil()))
        page.close()
    return out


def main() -> None:
    _limit()
    raw = sys.stdin.buffer.read()
    drawn = {"pdf": pdf, "picture": picture, "face": face}[sys.argv[1]](raw)
    sizes = [{"bytes": len(b), "width": w, "height": h} for b, w, h in drawn]
    sys.stdout.buffer.write(json.dumps(sizes).encode() + b"\n")
    for b, _, _ in drawn:
        sys.stdout.buffer.write(b)


if __name__ == "__main__":
    main()
