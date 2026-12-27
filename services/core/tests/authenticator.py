"""A passkey device made of software, for tests."""

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass, field
from typing import Any

import cbor2
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


PRESENT, VERIFIED, NEW = 0x01, 0x04, 0x40


@dataclass
class Authenticator:
    origin: str = "http://localhost:55173"
    site: str = "localhost"
    checks_person: bool = True
    count: int = 0
    id: bytes = field(default_factory=lambda: secrets.token_bytes(16))
    key: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )

    def _client(self, kind: str, challenge: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin}).encode()

    def _data(self, flags: int, more: bytes = b"") -> bytes:
        flags |= PRESENT | (VERIFIED if self.checks_person else 0)
        return (
            hashlib.sha256(self.site.encode()).digest()
            + bytes([flags])
            + self.count.to_bytes(4, "big")
            + more
        )

    # Its maker's certificate and the key to it, for one that says where it comes from
    signs_itself: bool = False
    maker: tuple[bytes, ec.EllipticCurvePrivateKey] | None = None

    def create(self, options: dict[str, Any]) -> dict[str, Any]:
        point = self.key.public_key().public_numbers()
        public = cbor2.dumps(
            {1: 2, 3: -7, -1: 1, -2: point.x.to_bytes(32, "big"), -3: point.y.to_bytes(32, "big")}
        )
        data = self._data(NEW, bytes(16) + len(self.id).to_bytes(2, "big") + self.id + public)
        client = self._client("webauthn.create", options["challenge"])
        said: dict[str, Any] = {"fmt": "none", "attStmt": {}}
        if self.maker or self.signs_itself:
            by = self.maker[1] if self.maker else self.key
            sig = by.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(SHA256()))
            said = {"fmt": "packed", "attStmt": {"alg": -7, "sig": sig}}
            if self.maker:
                said["attStmt"]["x5c"] = [self.maker[0]]
        return self._reply(
            clientDataJSON=client, attestationObject=cbor2.dumps(said | {"authData": data})
        )

    def use(self, options: dict[str, Any]) -> dict[str, Any]:
        client, data = self._client("webauthn.get", options["challenge"]), self._data(0)
        signed = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(SHA256()))
        return self._reply(clientDataJSON=client, authenticatorData=data, signature=signed)

    def _reply(self, **parts: bytes) -> dict[str, Any]:
        return {
            "id": _b64(self.id),
            "rawId": _b64(self.id),
            "type": "public-key",
            "response": {k: _b64(v) for k, v in parts.items()},
            "clientExtensionResults": {},
        }
