"""Codes from an authenticator app (RFC 6238), and recovery codes."""

import base64
import hmac
import secrets
import struct
import time
from urllib.parse import quote

import segno

STEP = 30
# Letters and digits that are not mistaken for each other
_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"


def new_secret() -> bytes:
    return secrets.token_bytes(20)


def readable(secret: bytes) -> str:
    return base64.b32encode(secret).decode()


def uri(secret: bytes, email: str) -> str:
    return f"otpauth://totp/Stratum:{quote(email)}?secret={readable(secret)}&issuer=Stratum"


def picture(address: str) -> str:
    """The QR code as a data address. Dark on white in both themes, because cameras need it."""
    return str(segno.make(address, error="m").svg_data_uri(scale=4, border=4, light="#fff"))


def code(secret: bytes, step: int) -> str:
    digest = hmac.digest(secret, struct.pack(">Q", step), "sha1")
    at = digest[-1] & 15
    number = struct.unpack(">I", digest[at : at + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def now() -> int:
    return int(time.time()) // STEP


def matching_step(secret: bytes, typed: str, last_step: int | None) -> int | None:
    """The step the code belongs to. One step early or late is allowed, but no code works twice."""
    found = None
    for step in (now() - 1, now(), now() + 1):
        if hmac.compare_digest(code(secret, step).encode(), typed.encode()):
            found = step
    return found if found is not None and found > (last_step or 0) else None


def new_recovery_codes() -> list[str]:
    def one() -> str:
        raw = "".join(secrets.choice(_ALPHABET) for _ in range(12))
        return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"

    return [one() for _ in range(10)]


def plain(typed: str) -> str:
    """As people type codes: with spaces, dashes or capitals."""
    return "".join(c for c in typed.casefold() if c.isalnum())
