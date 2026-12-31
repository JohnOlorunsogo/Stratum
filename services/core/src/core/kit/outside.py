"""Calls to an address that a customer gave us.

They could name a machine inside our own network. So the name is looked up once, every address it
has must be a public one, and the call goes to exactly the address that was checked.
"""

import asyncio
import ipaddress
import json
import socket
import zlib
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from core.kit.config import settings

MOST = 1_000_000


# Said with each call. Some pack their answers all the same
_UNPACKED = {"accept-encoding": "identity"}


class UnusableError(ValueError):
    """More came back than we are ready to hold, or packed in a way that we do not open."""


# Look public, but lead to an IPv4 address written inside them
_WRAPPED = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "2002::/16", "2001::/32")]


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif any(ip in n for n in _WRAPPED):
            return False
    return ip.is_global and not ip.is_multicast


def _is_ours(host: str) -> bool:
    """A stand-in on this very machine, while developing and in tests."""
    return settings().env in ("local", "test") and host in ("localhost", "127.0.0.1")


def check(url: str) -> str:
    """The host. Raises ValueError for what is not a plain https address."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if _is_ours(host):
        return host
    if parts.scheme != "https" or not host or parts.username or parts.password:
        raise ValueError("not an https address")
    if parts.port not in (None, 443):
        raise ValueError("not the usual port")
    return host


async def _find(host: str) -> str:
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise ValueError("no such host") from e
    addresses = [str(f[4][0]) for f in found]
    if not addresses or not all(map(_is_public, addresses)):
        raise ValueError("not a public address")
    return addresses[0]


async def _to(url: str) -> tuple[httpx.URL, dict[str, str], dict[str, str]]:
    """Where to go, with the header and the TLS name that say whom we mean."""
    host = check(url)
    to = httpx.URL(url)
    if _is_ours(host):
        return to, {}, {}
    # The certificate still has to be the one for the name
    return to.copy_with(host=await _find(host)), {"host": host}, {"sni_hostname": host}


async def is_public(url: str) -> bool:
    """Whether a call could go there. It does not say why not: that would tell of our network."""
    try:
        await _to(url)
    except ValueError, httpx.InvalidURL:
        return False
    return True


@asynccontextmanager
async def _http(silence: float) -> AsyncIterator[httpx.AsyncClient]:
    # Says that we are still there, or a firewall between forgets a call that is long silent
    alive = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]
    if hasattr(socket, "TCP_KEEPIDLE"):
        alive += [
            (socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 30),
            (socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 30),
        ]
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(silence, connect=10),
        transport=httpx.AsyncHTTPTransport(socket_options=alive, trust_env=False),
        trust_env=False,
        follow_redirects=False,
    ) as http:
        yield http


async def _read(reply: httpx.Response, most: int) -> bytes:
    """httpx would unpack each part whole before we could count it, and a few hundred bytes can
    hold gigabytes. So we open it ourselves, and never further than we are ready to hold."""
    packed = reply.headers.get("content-encoding", "identity").strip().lower()
    if packed not in ("", "identity", "gzip"):
        raise UnusableError("packed in another way than we asked for")
    opens = zlib.decompressobj(wbits=31) if packed == "gzip" else None
    body = bytearray()
    async for part in reply.aiter_raw():
        try:
            body += opens.decompress(part, most + 1 - len(body)) if opens else part
        except zlib.error:
            raise UnusableError("not packed as it says") from None
        if len(body) > most:
            raise UnusableError("too long an answer")
    return bytes(body)


async def fetch(
    url: str, *, form: dict[str, str] | None = None, auth: tuple[str, str] | None = None
) -> bytes:
    """GET, or POST when there is a form. Follows no redirects and reads no more than `MOST`."""
    to, headers, more = await _to(url)
    async with (
        asyncio.timeout(15),
        _http(10) as http,
        http.stream(
            "GET" if form is None else "POST", to, data=form, auth=auth,
            headers=_UNPACKED | headers,
            extensions=more,
        ) as reply,
    ):  # fmt: skip
        reply.raise_for_status()
        if reply.is_redirect:
            raise ValueError("redirects elsewhere")
        return await _read(reply, MOST)


@dataclass(frozen=True)
class Reply:
    status: int
    headers: Mapping[str, str]
    # None when it is no JSON object
    found: dict[str, Any] | None


async def ask(
    url: str, body: Mapping[str, Any], headers: Mapping[str, str], *, near: bool = False,
    seconds: float = 600, most: int = 2 * MOST,
) -> Reply:  # fmt: skip
    """POST JSON to something that may take minutes. Cancelling the task ends the call.

    `near` is only for an address that whoever runs the server wrote down, never for one that came
    from a customer: it may lead into our own network.
    """
    to, ours, more = (httpx.URL(url), {}, {}) if near else await _to(url)
    async with (
        asyncio.timeout(seconds),
        _http(seconds) as http,
        http.stream(
            "POST", to, json=body, headers={**_UNPACKED, **headers, **ours}, extensions=more
        ) as reply,
    ):  # fmt: skip
        if reply.is_redirect:
            raise ValueError("redirects elsewhere")
        raw = await _read(reply, most)
    try:
        found = json.loads(raw)
    except ValueError, RecursionError:
        found = None
    return Reply(reply.status_code, reply.headers, found if isinstance(found, dict) else None)


async def fetch_json(
    url: str, *, form: dict[str, str] | None = None, auth: tuple[str, str] | None = None
) -> dict[str, Any]:
    found = json.loads(await fetch(url, form=form, auth=auth))
    if not isinstance(found, dict):
        raise ValueError("not an object")
    return found
