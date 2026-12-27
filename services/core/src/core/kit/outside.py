"""Calls to an address that a customer gave us.

They could name a machine inside our own network. So the name is looked up once, every address it
has must be a public one, and the call goes to exactly the address that was checked.
"""

import asyncio
import ipaddress
import json
import socket
from typing import Any
from urllib.parse import urlsplit

import httpx

from core.kit.config import settings

MOST = 1_000_000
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


async def fetch(
    url: str, *, form: dict[str, str] | None = None, auth: tuple[str, str] | None = None
) -> bytes:
    """GET, or POST when there is a form. Follows no redirects and reads no more than `MOST`."""
    host = check(url)
    to, headers, more = httpx.URL(url), {}, {}
    if not _is_ours(host):
        headers["host"] = host
        # The certificate still has to be the one for the name
        more["sni_hostname"] = host
        to = to.copy_with(host=await _find(host))
    async with (
        asyncio.timeout(15),
        httpx.AsyncClient(timeout=10, trust_env=False, follow_redirects=False) as http,
        http.stream(
            "GET" if form is None else "POST", to, data=form, auth=auth, headers=headers,
            extensions=more,
        ) as reply,
    ):  # fmt: skip
        reply.raise_for_status()
        if reply.is_redirect:
            raise ValueError("redirects elsewhere")
        body = b""
        async for part in reply.aiter_bytes():
            body += part
            if len(body) > MOST:
                raise ValueError("too long an answer")
    return body


async def fetch_json(
    url: str, *, form: dict[str, str] | None = None, auth: tuple[str, str] | None = None
) -> dict[str, Any]:
    found = json.loads(await fetch(url, form=form, auth=auth))
    if not isinstance(found, dict):
        raise ValueError("not an object")
    return found
