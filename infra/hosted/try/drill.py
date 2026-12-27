#!/usr/bin/env python3
"""Tries what has to work on the worst day, on this computer (AVL-4, AVL-6, OPS-2):

1. one firm's work goes back to a moment, and nothing of another firm moves
2. somebody hears of a stopped Core within 5 minutes
3. a new version starts and nobody at work notices
4. the server is lost with all its data, and everything comes back from the copies

    ./try.sh up && ./drill.py && ./try.sh down

It takes about 15 minutes and fails with the first promise that does not hold.
"""

import json
import os
import re
import secrets
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "probe"))
from probe import Failed, Person, app_code  # noqa: E402

URL, MAIL, ALARMS = (
    "https://stratum.localhost", "http://localhost:59025/api/v1", "http://localhost:59026/api/v1",
)  # fmt: skip
# The certificate is made here, by nobody that a computer trusts
ssl._create_default_https_context = ssl._create_unverified_context  # type: ignore[assignment]


def say(what: str) -> None:
    print(f"{datetime.now():%H:%M:%S}  {what}", flush=True)


def run(*args: str, quiet: bool = True) -> str:
    done = subprocess.run(  # noqa: S603
        args, cwd=HERE.parent, stdin=subprocess.DEVNULL, capture_output=True, text=True
    )
    if done.returncode:
        raise SystemExit(f"{' '.join(args)}\n{done.stdout[-3000:]}\n{done.stderr[-3000:]}")
    if not quiet:
        print(done.stderr, done.stdout)
    return done.stdout


def compose(*args: str) -> str:
    return run("docker", "compose", *args)


def letter(box: str, query: str, wait: float) -> str:
    until = time.monotonic() + wait
    while time.monotonic() < until:
        try:
            q = urllib.request.quote(query)  # type: ignore[attr-defined]
            with urllib.request.urlopen(f"{box}/search?query={q}") as r:  # noqa: S310
                found = json.load(r)["messages"]
            if found:
                with urllib.request.urlopen(f"{box}/message/{found[0]['ID']}") as r:  # noqa: S310
                    return str(json.load(r)["Text"])
        except OSError:
            pass
        time.sleep(1)
    raise SystemExit(f"No email within {wait:.0f} s: {query}")


class Firm(Person):
    """Someone who signs up, starts an organization and works there."""

    def __init__(self, name: str) -> None:
        email = f"{name.lower()}-{secrets.token_hex(4)}@drill.test"
        password = secrets.token_urlsafe(24)
        super().__init__({"url": URL, "email": email, "password": password})
        self.ask("POST", "/v1/auth/sign-up", {"email": email}, expect=202)
        token = re.search(r"#(\S+)", letter(MAIL, f"to:{email}", 60))
        assert token
        self.ask("POST", "/v1/auth/enrol", {"token": token[1]})
        step = {"token": token[1], "name": name, "password": password}
        app = self.ask("POST", "/v1/auth/enrol/password", step)
        self._s["app_secret"] = app["secret"]
        code = {"token": app["flow"], "code": app_code(app["secret"], time.time())}
        self.ask("POST", "/v1/auth/enrol/code", code)
        self.id = self.ask("POST", "/v1/orgs", {"name": name}, expect=201)["id"]
        self.org = f"/v1/orgs/{self.id}"
        self.files: dict[str, str] = {}

    def ask(self, method: str, path: str, *args: Any, **kw: Any) -> Any:
        """The drill takes longer than one token lasts."""
        try:
            return super().ask(method, path, *args, **kw)
        except Failed as e:
            if not str(e).endswith("401") or "/auth/" in path:
                raise
            super().ask("POST", "/v1/auth/refresh", expect=204)
            return super().ask(method, path, *args, **kw)

    def project(self, name: str, code: str) -> Any:
        return self.ask("POST", f"{self.org}/projects", {"name": name, "code": code}, expect=201)

    def task(self, project: str, title: str) -> Any:
        made = {"project_id": project, "title": title}
        return self.ask("POST", f"{self.org}/tasks", made, expect=201)

    def file(self, project: str, name: str, content: bytes) -> str:
        new = {"project_id": project, "name": name, "size": len(content)}
        upload = self.ask("POST", f"{self.org}/uploads", new, expect=201)
        for link in upload["links"]:
            put = urllib.request.Request(link["url"], data=content, method="PUT")  # noqa: S310
            with urllib.request.urlopen(put) as r:  # noqa: S310
                assert r.status == 200
        made = self.ask("POST", f"{self.org}/uploads/{upload['id']}/complete")
        self.files[made["id"]] = f"{self.id}/{made['latest']['id']}"
        return str(made["id"])

    def titles(self, project: str) -> list[str]:
        found = self.ask("GET", f"{self.org}/tasks?project_id={project}&limit=100")["items"]
        return sorted(t["title"] for t in found)


def stored(key: str) -> bool:
    script = f'. places.sh; rclone lsf "live:files/{key}"'
    return bool(compose("exec", "-T", "backup", "bash", "-c", script).strip())


def copy_files() -> None:
    compose("exec", "-T", "backup", "copy-away.sh", "files")


def until_sent() -> None:
    """Every change so far has left the server."""
    began = time.monotonic()
    wal = compose("exec", "-T", "postgres", "psql", "-U", "postgres", "-XAtqc",
                  "SELECT pg_walfile_name(pg_current_wal_lsn())").strip()  # fmt: skip
    while True:
        sent = compose(
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            "postgres",
            "-XAtqc",
            "SELECT coalesce(max(last_archived_wal), '') FROM pg_stat_archiver",
        )
        if sent.strip()[:24] >= wal:
            break
        if time.monotonic() - began > 120:
            raise SystemExit("Changes do not leave the server within a minute")
        time.sleep(2)
    say(f"the last change left the server after {time.monotonic() - began:.0f} s")


def one_firm(a: Firm, b: Firm) -> None:
    work, extra = a.project("Harbor", "HAR")["id"], a.project("Annex", "ANN")["id"]
    first = a.task(work, "Survey")
    a.task(work, "Draw")
    a.task(extra, "Paint")
    plan = a.file(work, "plan.txt", b"The plan")
    theirs = b.project("Bridge", "BRI")["id"]
    b.task(theirs, "Before")
    copy_files()
    time.sleep(2)
    moment = datetime.now(timezone.utc)
    time.sleep(2)

    say("a bad afternoon")
    a.ask("PATCH", f"{a.org}/tasks/{first['id']}", {"title": "Ruined"}, If_Match='"1"')
    a.ask("DELETE", f"{a.org}/projects/{extra}", expect=204)
    a.ask("DELETE", f"{a.org}/files/{plan}", expect=204)
    a.task(work, "Never was")
    b.task(theirs, "After")
    key = a.files[plan]
    until = time.monotonic() + 180
    while stored(key):
        if time.monotonic() > until:
            raise SystemExit("The storage did not erase the deleted file")
        time.sleep(3)
    copy_files()
    until_sent()

    began = time.monotonic()
    print(run("./restore-organization.sh", a.id, moment.isoformat(sep=" ")))
    say(f"restored in {time.monotonic() - began:.0f} s")
    assert a.titles(work) == ["Draw", "Survey"], a.titles(work)
    assert a.titles(extra) == ["Paint"]
    assert a.ask("GET", f"{a.org}/files/{plan}")["name"] == "plan.txt"
    assert stored(key), "the file itself is not back"
    assert b.titles(theirs) == ["After", "Before"]
    say("ok: one firm is back at the moment, the other kept what it did since")
    a.kept, b.kept = work, theirs  # type: ignore[attr-defined]


def alarm() -> None:
    began = time.monotonic()
    compose("stop", "core")
    letter(ALARMS, 'subject:"PartIsDown"', 300)
    say(f"ok: somebody heard that Core stopped after {time.monotonic() - began:.0f} s")
    compose("up", "-d", "--wait", "core")


def update(a: Firm) -> None:
    """A new version, while somebody works."""
    before = compose("ps", "-q", "core").split()
    done, asked = threading.Event(), Counter[str]()

    def work() -> None:
        while not done.is_set():
            try:
                a.titles(a.kept)  # type: ignore[attr-defined]
                asked["answered"] += 1
            except (Failed, OSError) as e:
                asked[str(e)] += 1
            time.sleep(0.1)

    someone = threading.Thread(target=work)
    someone.start()
    try:
        print(run("./update.sh"))
    finally:
        done.set()
        someone.join()
    after = compose("ps", "-q", "core").split()
    assert len(after) == 2, after
    assert not set(before) & set(after), "the old version still runs"
    assert set(asked) == {"answered"}, asked
    say(f"ok: a new version, and all of {asked['answered']} requests meanwhile were answered")


def everything(a: Firm, b: Firm) -> None:
    key = a.files[a.file(a.kept, "late.txt", b"Late")]  # type: ignore[attr-defined]
    b.task(b.kept, "Last")  # type: ignore[attr-defined]
    waste = a.file(a.kept, "waste.txt", b"Waste")  # type: ignore[attr-defined]
    gone = a.files[waste]
    copy_files()
    a.ask("DELETE", f"{a.org}/files/{waste}", expect=204)
    until = time.monotonic() + 180
    while stored(gone) and time.monotonic() < until:
        time.sleep(3)
    copy_files()
    until_sent()
    say("the server is lost")
    compose("down")
    run("docker", "volume", "rm", "stratum-hosted_postgres", "stratum-hosted_garage")
    # The storage of the other company is somewhere else, and still there
    compose("up", "-d", "--wait", "elsewhere", "elsewhere-door")
    began = time.monotonic()
    os.environ["OLD_SERVER_IS_OFF"] = "yes"
    print(run("./restore-everything.sh"))
    took = time.monotonic() - began
    assert not stored(gone), "a file that was deleted is back"
    again = subprocess.run(["./restore-everything.sh"], cwd=HERE.parent, capture_output=True)  # noqa: S607
    if again.returncode == 0:
        raise SystemExit("It would write over a database that is there")
    assert b.titles(b.kept) == ["After", "Before", "Last"]  # type: ignore[attr-defined]
    assert a.titles(a.kept) == ["Draw", "Survey"]  # type: ignore[attr-defined]
    assert stored(key)
    b.task(b.kept, "Life goes on")  # type: ignore[attr-defined]
    assert took < 4 * 3600
    say(f"ok: all of it is back after {took / 60:.0f} minutes, sign-ins included")


def main() -> None:
    if "APP_HOST=stratum.localhost\n" not in (HERE.parent / ".env").read_text():
        raise SystemExit("This loses a server on purpose. Only for the one that try.sh made")
    # Many new organizations from one address are held until an operator has looked at them
    compose("exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "core", "-qc",
            "UPDATE identity.organization SET created_from = NULL")  # fmt: skip
    say("two firms sign up")
    a, b = Firm("Quay"), Firm("Ridge")
    one_firm(a, b)
    alarm()
    update(a)
    everything(a, b)
    say("all promises hold")


if __name__ == "__main__":
    main()
