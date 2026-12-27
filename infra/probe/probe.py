#!/usr/bin/env python3
"""Uses Stratum as a person would, every minute, from outside: signs in, reads, edits a task and
logs time. When that fails twice in a row it writes an email, and again when all is well. It also
writes the public status page.

Run it on another machine than Stratum, best in more than one place. It needs Python 3.9 or later
and nothing else:

    python3 probe.py settings.json          for ever
    python3 probe.py settings.json once     one round, to try it

settings.json, which only its owner may read:

    {
      "url": "https://app.example.com",
      "email": "probe@example.com", "password": "…", "app_secret": "ABCD EFGH …",
      "smtp": "smtps://user:password@smtp.example.com:465",
      "from": "status@example.com", "to": "you@example.com",
      "place": "Frankfurt",
      "folder": "/srv/status"
    }

The account is one of your own, in an organization of its own with one project and one task in it.
`folder` is what a web server shows as the status page. Words in a file notice.txt there are shown
at its top.
"""

import base64
import hmac
import html
import json
import os
import smtplib
import stat
import struct
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

EVERY = 60
# Two rounds. One can be the network of this machine
FAILED = 2
TIMEOUT = 10
# Fewer sign-ins than rounds, because each is written into the audit log
SIGN_IN_EVERY = 3
DAYS = 90
PARTS = {
    "sign_in": "Sign in",
    "read": "Open projects and tasks",
    "edit": "Edit tasks",
    "time": "Log time",
}


class Failed(Exception):
    pass


def app_code(secret: str, at: float) -> str:
    plain = secret.replace(" ", "").upper()
    key = base64.b32decode(plain + "=" * (-len(plain) % 8))
    digest = hmac.digest(key, struct.pack(">Q", int(at) // 30), "sha1")
    where = digest[-1] & 15
    number = struct.unpack(">I", digest[where : where + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


class Person:
    """What a browser would do, with its cookies."""

    def __init__(self, settings: dict[str, str]) -> None:
        self._s, self._base = settings, settings["url"].rstrip("/")
        self._jar = CookieJar()
        self._http = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._jar))
        self._org = self._project = self._task = ""
        self._last_code = ""
        self._rounds = 0

    def ask(
        self, method: str, path: str, body: Any = None, expect: int = 200, **headers: str
    ) -> Any:
        request = urllib.request.Request(  # noqa: S310
            f"{self._base}{path}", method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "stratum-probe",
                     "Origin": self._base, **{k.replace("_", "-"): v for k, v in headers.items()}},
        )  # fmt: skip
        try:
            with self._http.open(request, timeout=TIMEOUT) as r:
                status, content = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, content = e.code, b""
        except OSError as e:
            raise Failed(f"{method} {path.split('?')[0]}: {type(e).__name__}") from e
        if status != expect:
            raise Failed(f"{method} {path.split('?')[0]} answered {status}")
        return json.loads(content) if content else None

    def sign_in(self) -> None:
        if self._rounds % SIGN_IN_EVERY and self._org:
            self._rounds += 1
            return
        self._rounds = 0
        if self._org:
            # An ended session opens nothing any more
            before = [c for c in self._jar if c.name.endswith("access")]
            self.ask("POST", "/v1/auth/sign-out", expect=204)
            for cookie in before:
                self._jar.set_cookie(cookie)
            self.ask("GET", "/v1/me", expect=401)
        self._org = ""
        who = {"email": self._s["email"], "password": self._s["password"]}
        flow = self.ask("POST", "/v1/auth/password", who)["flow"]
        code = app_code(self._s["app_secret"], time.time())
        while code == self._last_code:  # Each works once
            time.sleep(1)
            code = app_code(self._s["app_secret"], time.time())
        self._last_code = code
        self.ask("POST", "/v1/auth/second-factor", {"flow": flow, "code": code}, expect=204)
        self._org = f"/v1/orgs/{self.ask('GET', '/v1/me')['organizations'][0]['id']}"
        self._rounds = 1

    def read(self) -> None:
        self._project = self.ask("GET", f"{self._org}/projects")["items"][0]["id"]
        tasks = self.ask("GET", f"{self._org}/tasks?project_id={self._project}")["items"]
        self._task = tasks[0]["id"]

    def edit(self) -> None:
        path = f"{self._org}/tasks/{self._task}"
        now = self.ask("GET", path)
        priority = 1 if now["priority"] == 0 else 0
        self.ask("PATCH", path, {"priority": priority}, If_Match=f'"{now["version"]}"')
        if self.ask("GET", path)["priority"] != priority:
            raise Failed("the change was not kept")

    def time(self) -> None:
        entry = self.ask(
            "POST", f"{self._org}/time-entries",
            {"project_id": self._project, "task_id": self._task, "seconds": 60,
             "worked_on": datetime.now(timezone.utc).date().isoformat(), "billable": False}, expect=201,
        )  # fmt: skip
        self.ask("DELETE", f"{self._org}/time-entries/{entry['id']}", expect=204)

    def one_round(self) -> dict[str, str]:
        """What went wrong with each part, or nothing. A part fails with the one it needs: nobody
        can edit tasks who cannot sign in."""
        steps: dict[str, tuple[Callable[[], None], str]] = {
            "sign_in": (self.sign_in, ""), "read": (self.read, "sign_in"),
            "edit": (self.edit, "read"), "time": (self.time, "read"),
        }  # fmt: skip
        found: dict[str, str] = {}
        for part, (step, needs) in steps.items():
            found[part] = found.get(needs, "")
            if found[part]:
                continue
            try:
                step()
            except Failed as e:
                found[part] = str(e)
            except (KeyError, IndexError, TypeError, ValueError) as e:
                found[part] = f"an answer that makes no sense ({type(e).__name__})"
        if any(found.values()):
            self._org = ""  # From the start next time
        return found


def write_email(settings: dict[str, str], subject: str, words: str) -> None:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings["from"], settings["to"], subject
    message.set_content(words)
    server = urlsplit(settings["smtp"])
    kind = smtplib.SMTP_SSL if server.scheme == "smtps" else smtplib.SMTP
    with kind(server.hostname or "", server.port or 0, timeout=20) as smtp:
        if server.scheme == "smtp+tls":
            smtp.starttls()
        if server.username:
            smtp.login(unquote(server.username), unquote(server.password or ""))
        smtp.send_message(message)


class Watch:
    """Remembers how each part was, tells someone when that changes, and writes the page."""

    def __init__(self, settings: dict[str, str]) -> None:
        self._s, self._folder = settings, Path(settings["folder"])
        self._folder.mkdir(parents=True, exist_ok=True)
        self._file = self._folder / "status.json"
        try:
            self._state = json.loads(self._file.read_text())
        except (OSError, ValueError):
            self._state = {"parts": {}, "days": {}}
        # An email that did not go out is tried again in the next round
        self._unsent: list[tuple[str, str]] = []

    def take(self, found: dict[str, str], now: datetime) -> None:
        day = self._state["days"].setdefault(now.date().isoformat(), {"rounds": 0, "failed": {}})
        day["rounds"] += 1
        fell, rose = [], []
        for part, wrong in found.items():
            state = self._state["parts"].setdefault(part, {"times": 0, "since": None})
            if wrong:
                state["times"] += 1
                day["failed"][part] = day["failed"].get(part, 0) + 1
                if state["times"] == FAILED:
                    state["since"] = now.isoformat(timespec="seconds")
                    fell.append(f"{PARTS[part]}: {wrong}")
            else:
                if state["since"]:
                    rose.append(f"{PARTS[part]}, since {state['since']}")
                state |= {"times": 0, "since": None}
        place = self._s.get("place", "outside")
        if fell:
            self._unsent.append((f"Stratum does not work, seen from {place}", "\n".join(fell)))
        if rose:
            self._unsent.append((f"Stratum works again, seen from {place}", "\n".join(rose)))
        keep = (now.date() - timedelta(days=DAYS)).isoformat()
        self._state["days"] = {k: v for k, v in self._state["days"].items() if k > keep}
        self._state["at"] = now.isoformat(timespec="seconds")
        self._write(self._file, json.dumps(self._state))
        self._write(self._folder / "index.html", self._page(now))
        while self._unsent:
            try:
                write_email(self._s, *self._unsent[0])
            except (OSError, smtplib.SMTPException) as e:
                print(f"an email did not go out: {type(e).__name__}", file=sys.stderr, flush=True)
                break
            self._unsent.pop(0)

    @staticmethod
    def _write(file: Path, words: str) -> None:
        """Whole or not at all, because someone may be reading it."""
        new = file.with_suffix(".new")
        new.write_text(words)
        new.replace(file)

    def _part(self, part: str, today: date) -> str:
        down = bool(self._state["parts"].get(part, {}).get("since"))
        rounds = failed = 0
        bars = []
        for back in range(DAYS - 1, -1, -1):
            name = (today - timedelta(days=back)).isoformat()
            day = self._state["days"].get(name)
            if not day:
                bars.append("<i></i>")
                continue
            bad = day["failed"].get(part, 0)
            rounds, failed = rounds + day["rounds"], failed + bad
            kind = "good" if not bad else "some" if bad / day["rounds"] < 0.05 else "bad"
            bars.append(f'<i class="{kind}"></i>')
        first, whole = min(self._state["days"]), (today - timedelta(days=DAYS - 1)).isoformat()
        span = f"of the last {DAYS} days" if first <= whole else f"since {first}"
        share = f"{100 * (1 - failed / rounds):.2f}% {span}"
        return (
            f"<li><h2>{PARTS[part]}</h2><p>{'Does not work' if down else 'Works'}</p>"
            f'<div class="days" role="img" aria-label="Worked {share}">'
            f"{''.join(bars)}</div><small>{share}</small></li>"
        )

    def _page(self, now: datetime) -> str:
        down = [p for p in PARTS if self._state["parts"].get(p, {}).get("since")]
        head = (
            "Everything works" if not down else
            "Stratum does not work" if len(down) == len(PARTS) else "Some things do not work"
        )  # fmt: skip
        try:
            notice = (self._folder / "notice.txt").read_text().strip()
        except OSError:
            notice = ""
        said = f'<p class="notice">{html.escape(notice)}</p>' if notice else ""
        parts = "".join(self._part(p, now.date()) for p in PARTS)
        return _PAGE.format(head=head, said=said, parts=parts, at=f"{now:%Y-%m-%d %H:%M}")


_PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><title>{head} · Stratum status</title>
<meta name="viewport" content="width=device-width">
<style>
:root{{color-scheme:light dark;--sheet:light-dark(#f8fbfa,#14191c);--ink:light-dark(#1b2226,#e8edee);
--quiet:light-dark(#4d5a60,#a5b2b7);--rule:light-dark(#c9d4d6,#36434a);--good:light-dark(#2f7d4f,#5fb582);
--some:light-dark(#a86a00,#e0a33c);--bad:light-dark(#b3261e,#f08a80)}}
body{{margin:0;background:var(--sheet);color:var(--ink);font:16px/1.5 system-ui,sans-serif}}
main{{max-width:44rem;margin:0 auto;padding:4rem 1.25rem}}
h1{{font-size:1.75rem;margin:0 0 1.5rem;text-wrap:balance}}
.notice{{border:1px solid var(--rule);padding:1rem;white-space:pre-line}}
ul{{list-style:none;margin:0;padding:0}}
li{{border-top:1px solid var(--rule);padding:1.25rem 0;display:grid;grid-template-columns:1fr auto;gap:.25rem 1rem}}
h2{{font-size:1rem;margin:0}}li p{{margin:0}}
.days{{grid-column:1/-1;display:flex;align-items:flex-end;gap:1px;height:1.5rem}}
.days i{{flex:1;height:100%;background:var(--rule)}}.days .good{{background:var(--good)}}
.days .some{{background:var(--some);height:75%}}.days .bad{{background:var(--bad);height:50%}}
small,footer{{color:var(--quiet)}}small{{grid-column:1/-1}}footer{{border-top:1px solid var(--rule);padding-top:1rem}}
</style>
<main><h1>{head}</h1>{said}<ul>{parts}</ul>
<footer>Checked every minute by using it. Last at {at} UTC. A shorter bar is a day with failures.
</footer></main></html>
"""


def read_settings(path: str) -> dict[str, str]:
    if stat.S_IMODE(os.stat(path).st_mode) & 0o077:
        raise SystemExit(f"Others can read {path}, which holds a password. Run: chmod 600 {path}")
    found: dict[str, str] = json.loads(Path(path).read_text())
    return found


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    settings = read_settings(argv[0])
    person, watch = Person(settings), Watch(settings)
    while True:
        began = time.monotonic()
        found = person.one_round()
        watch.take(found, datetime.now(timezone.utc))
        if argv[1:] == ["once"]:
            for part, wrong in found.items():
                print(f"{PARTS[part]}: {wrong or 'works'}")
            return int(any(found.values()))
        time.sleep(max(1.0, EVERY - (time.monotonic() - began)))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
