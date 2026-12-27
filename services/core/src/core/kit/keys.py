"""Everything made with the secret key: access tokens, links in emails, sealed values.

Each use has its own key derived from the secret, so a value made for one cannot serve another.
"""

import base64
import binascii
import hmac
import os
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from uuid import UUID

import jwt
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from core.kit.config import settings

ACCESS_LENGTH = timedelta(minutes=10)
_ISSUER = "stratum-core"


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(value: str) -> bytes | None:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except ValueError, binascii.Error:
        return None
    # Only the one spelling of a value counts, so a token cannot be altered and still work
    return raw if _encode(raw) == value else None


class _Ring:
    """One secret and the keys derived from it."""

    def __init__(self, secret: str) -> None:
        self._secret = secret.encode()
        self.id = self.key("id")[:4]
        self.signing = Ed25519PrivateKey.from_private_bytes(self.key("access"))

    def key(self, purpose: str) -> bytes:
        return HKDF(SHA256(), 32, salt=None, info=f"stratum/{purpose}".encode()).derive(
            self._secret
        )

    def mac(self, purpose: str, data: bytes) -> bytes:
        return hmac.digest(self.key(f"mac/{purpose}"), data, "sha256")


class Keys:
    def __init__(self, secrets: list[str]) -> None:
        self._rings = [_Ring(s) for s in secrets]
        self._now = self._rings[0]
        self._by_id = {r.id.hex(): r for r in self._rings}

    # --- access tokens: checked without the database, then against it -------

    def access_token(self, user_id: UUID, session_id: UUID) -> str:
        now = datetime.now(UTC)
        claims = {
            "iss": _ISSUER,
            "sub": str(user_id),
            "sid": str(session_id),
            "cell": settings().cell,
            "iat": now,
            "exp": now + ACCESS_LENGTH,
        }
        return jwt.encode(claims, self._now.signing, "EdDSA", headers={"kid": self._now.id.hex()})

    def read_access_token(self, token: str) -> tuple[UUID, UUID] | None:
        """The user and session it names, or None if it is not ours or has run out."""
        try:
            ring = self._by_id.get(jwt.get_unverified_header(token).get("kid", ""))
            if ring is None:
                return None
            claims = jwt.decode(
                token,
                ring.signing.public_key(),
                algorithms=["EdDSA"],
                issuer=_ISSUER,
                options={"require": ["exp", "sub", "sid", "iss"]},
            )
            return UUID(claims["sub"]), UUID(claims["sid"])
        except jwt.PyJWTError, ValueError:
            return None

    # --- names nobody else can make up --------------------------------------

    def token(self, purpose: str, data: bytes) -> str:
        """The same data always gives the same token, so nothing needs to be stored."""
        return _encode(data + self._now.mac(purpose, data))

    def read_token(self, purpose: str, token: str, length: int) -> bytes | None:
        raw = _decode(token)
        if raw is None or len(raw) != length + 32:
            return None
        data, mac = raw[:length], raw[length:]
        for ring in self._rings:
            if hmac.compare_digest(ring.mac(purpose, data), mac):
                return data
        return None

    def link(self, purpose: str, *ids: UUID) -> str:
        return self.token(purpose, b"".join(i.bytes for i in ids))

    def read_link(self, purpose: str, token: str, count: int = 1) -> tuple[UUID, ...] | None:
        data = self.read_token(purpose, token, 16 * count)
        if data is None:
            return None
        return tuple(UUID(bytes=data[i : i + 16]) for i in range(0, len(data), 16))

    def digest(self, purpose: str, value: str) -> bytes:
        """A one-way hash that is useless without the key, even for short values."""
        return self._now.mac(purpose, value.encode())

    def digests(self, purpose: str, value: str) -> list[bytes]:
        """Every form the hash may have been stored in, newest key first."""
        return [r.mac(purpose, value.encode()) for r in self._rings]

    # --- values we must read back --------------------------------------------

    def seal(self, purpose: str, value: bytes, owner: UUID) -> bytes:
        """Encrypt for one owner. Copied to another person's row, it does not open."""
        nonce = os.urandom(12)
        body = AESGCM(self._now.key(f"seal/{purpose}")).encrypt(nonce, value, owner.bytes)
        return self._now.id + nonce + body

    def unseal(self, purpose: str, sealed: bytes, owner: UUID) -> bytes:
        ring = self._by_id.get(sealed[:4].hex())
        if ring is None:
            raise ValueError("sealed with a key that is no longer listed")
        try:
            cipher = AESGCM(ring.key(f"seal/{purpose}"))
            return cipher.decrypt(sealed[4:16], sealed[16:], owner.bytes)
        except InvalidTag as e:
            raise ValueError("sealed value was altered") from e

    def reseal(self, purpose: str, sealed: bytes, owner: UUID) -> bytes | None:
        """The same value closed with the newest key, or None if it is already."""
        if sealed[:4] == self._now.id:
            return None
        return self.seal(purpose, self.unseal(purpose, sealed, owner), owner)


@lru_cache
def keys() -> Keys:
    return Keys(settings().secret_keys)
