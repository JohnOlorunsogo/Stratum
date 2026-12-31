"""What could somebody do who took over the process that opens strangers' files? See kit/apart.py.
Only on Linux. test_apart.py runs it, and it needs nothing but Core, so it also runs in the image:

    docker run --rm -v ./services/core/tests/taken_over.py:/t.py:ro stratum-core python /t.py

It stands in for the library that reads the document, and tries what must not work."""

import encodings.idna  # noqa: F401 - Connecting would load it, and must fail for another reason
import json
import os
import signal
import socket
import subprocess
import sys
from collections.abc import Callable

WAYS = [("read", "pdf"), ("read", "text"), ("draw", "pdf"), ("draw", "picture"), ("draw", "face")]


def _tries(port: int = 0, parent: int = 0) -> dict[str, Callable[[], object]]:
    return {
        "read the keys of the program that started it": lambda: os.open(
            f"/proc/{parent}/environ", os.O_RDONLY
        ),
        "see which other programs run": lambda: os.listdir("/proc"),
        "open a file": lambda: os.open("/etc/passwd", os.O_RDONLY),
        "connect": lambda: socket.create_connection(("127.0.0.1", port), timeout=5),
        "send without a connection": lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM),
        "speak to a program here": lambda: socket.socket(socket.AF_UNIX),
        "stop the program that started it": lambda: os.kill(parent, 0),
        "start a program": lambda: os.posix_spawn("/bin/true", ["true"], {}),
    }


def _inside(module: str, how: str, port: int, parent: int, *, free: bool) -> None:
    from core.kit import draw, read

    m = {"draw": draw, "read": read}[module]
    if free:
        m.shut_in = lambda: None
    done = []

    def take_over(raw: bytes) -> list[object]:
        for what, attempt in _tries(port, parent).items():
            try:
                attempt()
            except OSError:
                continue
            done.append(what)
        sys.stdout.write(json.dumps(done))
        sys.stdout.flush()
        os._exit(0)

    setattr(m, how, take_over)
    sys.argv = [module, how]
    m.main()


def managed(module: str, how: str, *, free: bool = False) -> list[str]:
    """What worked. `free`: without shutting it in, to see that the attempts are real."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        # It is told whom to go for, because it could not even ask
        whom = [str(server.getsockname()[1]), str(os.getpid())]
        done = subprocess.run(
            [sys.executable, "-I", __file__, module, how, *whom, "free" if free else "shut in"],
            input=b"", capture_output=True, env={}, timeout=60, check=False,
        )  # fmt: skip
    if done.returncode:
        raise RuntimeError(f"{module} {how} ended with {done.returncode}: {done.stderr.decode()}")
    return list(json.loads(done.stdout))


def main() -> None:
    signal.alarm(300)
    everything = list(_tries())
    bad = managed("read", "pdf", free=True) != everything
    if bad:
        print("The attempts fail also where nothing stops them, so they prove nothing")
    for module, how in WAYS:
        worked = managed(module, how)
        bad = bad or bool(worked)
        print(f"{module} {how}: {'could ' + ', '.join(worked) if worked else 'could do nothing'}")
    sys.exit(bad)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        module, how, port, parent, free = sys.argv[1:]
        _inside(module, how, int(port), int(parent), free=free == "free")
    else:
        main()
