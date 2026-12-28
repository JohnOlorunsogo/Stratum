"""Has a document drawn as pictures by a process of its own: see draw.py."""

import asyncio
import json
import sys
from typing import Literal


class Undrawable(Exception):
    pass


async def draw(
    how: Literal["pdf", "picture", "face"], raw: bytes, *, seconds: float
) -> list[tuple[bytes, int, int]]:
    """Each picture with its width and height."""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-m", "core.kit.draw", how,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, env={},
    )  # fmt: skip
    try:
        async with asyncio.timeout(seconds):
            out, _ = await process.communicate(raw)
    except TimeoutError as e:
        raise Undrawable("it took too long") from e
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise Undrawable(f"the drawing ended with {process.returncode}")
    first, _, rest = out.partition(b"\n")
    pages, at = [], 0
    for size in json.loads(first):
        pages.append((rest[at : at + size["bytes"]], size["width"], size["height"]))
        at += size["bytes"]
    if not pages:
        raise Undrawable("it has no pages")
    return pages
