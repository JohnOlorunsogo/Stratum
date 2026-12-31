"""A process of its own for what strangers made: it gets no settings, no keys, little memory and
little time. draw.py and read.py run as one. They import nothing of the app but this.

Whoever takes such a process over is still the same user in the same container as the program that
started it. So on Linux it gives up nearly all system calls before it sees the document: it opens no
file, also not what /proc tells of other programs, reaches no network, and starts and stops nothing.
tests/taken_over.py tries all that."""

import asyncio
import contextlib
import os
import struct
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


# All that is left: to count, to take memory, to read what is open and write the answer, and to end.
# The numbers are for x86_64 and for aarch64
_LEFT = {
    "read": (0, 63),
    "write": (1, 64),
    "close": (3, 57),
    "fstat": (5, 80),
    "lseek": (8, 62),
    "mmap": (9, 222),
    "mprotect": (10, 226),
    "munmap": (11, 215),
    "brk": (12, 214),
    "rt_sigaction": (13, 134),
    "rt_sigprocmask": (14, 135),
    "rt_sigreturn": (15, 139),
    "mremap": (25, 216),
    "madvise": (28, 233),
    "exit": (60, 93),
    "futex": (202, 98),
    "clock_gettime": (228, 113),
    "exit_group": (231, 94),
    "getrandom": (318, 278),
}
# How the kernel calls each kind of processor, and the number of its call "seccomp"
_MACHINES = {"x86_64": (0, 0xC000003E, 317), "aarch64": (1, 0xC00000B7, 277)}


def shut_in() -> None:
    """Before such a process reads the document, and after it has loaded all it needs for that: it
    can load nothing afterwards."""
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
    if sys.platform == "linux":
        _give_up_system_calls()


def _give_up_system_calls() -> None:
    """For good. If that fails, so does the process: it opens nothing without."""
    import ctypes

    which, machine, seccomp = _MACHINES[os.uname().machine]
    load, equal, answer = 0x20, 0x15, 0x06  # BPF_LD | W | ABS, BPF_JMP | JEQ | K, BPF_RET | K
    allow, refuse, kill = 0x7FFF0000, 0x00050001, 0x80000000  # Refused ones get EPERM
    left = [numbers[which] for numbers in _LEFT.values()]
    steps = [
        # The numbers mean something else to a program for another processor
        (load, 0, 0, 4),
        (equal, 1, 0, machine),
        (answer, 0, 0, kill),
        (load, 0, 0, 0),
        *((equal, len(left) - i, 0, number) for i, number in enumerate(left)),
        (answer, 0, 0, refuse),
        (answer, 0, 0, allow),
    ]
    raw = ctypes.create_string_buffer(b"".join(struct.pack("=HBBI", *s) for s in steps))
    program = ctypes.create_string_buffer(struct.pack("@HP", len(steps), ctypes.addressof(raw)))
    libc = ctypes.CDLL(None, use_errno=True)
    number = ctypes.c_long
    # PR_SET_NO_NEW_PRIVS, without which only root may do the next
    done = libc.prctl(38, number(1), number(0), number(0), number(0))
    # SECCOMP_SET_MODE_FILTER, for every thread there is (SECCOMP_FILTER_FLAG_TSYNC)
    done = done or libc.syscall(number(seccomp), number(1), number(1), program)
    if done:
        raise OSError(ctypes.get_errno(), "the system calls could not be given up")
