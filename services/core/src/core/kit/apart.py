"""A process of its own for what strangers made: it gets no settings, no keys, little memory and
little time. draw.py and read.py run as one. They import nothing of the app but this."""

import asyncio
import contextlib
import sys


class Failed(Exception):
    pass


async def ask(module: str, how: str, raw: bytes, *, seconds: float) -> bytes:
    """What the process said about the document. `module` is one of core.kit."""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-m", f"core.kit.{module}", how,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, env={},
    )  # fmt: skip
    try:
        async with asyncio.timeout(seconds):
            out, _ = await process.communicate(raw)
    except TimeoutError as e:
        raise Failed("it took too long") from e
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise Failed(f"it ended with {process.returncode}")
    return out


def shut_in() -> None:
    """The first thing such a process does."""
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
