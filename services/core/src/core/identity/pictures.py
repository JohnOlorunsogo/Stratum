"""The picture of a person, shown in place of their initials."""

import asyncio
import base64
import binascii
from collections.abc import Collection
from uuid import UUID

from pydantic import BaseModel

from core.identity.organizations import org_of
from core.kit.db import Tx
from core.kit.drawing import Undrawable, draw
from core.kit.errors import Problem
from core.kit.limits import Rule

# Each one is drawn anew here, which takes a moment of a processor
CHANGES = Rule("picture", 30, 3600)
# As sent, in base64. The apps make it small before they send it
LARGEST = 2_000_000
_SECONDS = 10
# Each takes much memory for a moment
_AT_ONCE = asyncio.Semaphore(2)


class PersonPicture(BaseModel):
    user_id: UUID
    # A data address, to show as it is
    picture: str


def _address(image: bytes) -> str:
    return "data:image/webp;base64," + base64.b64encode(image).decode()


async def make(sent: str) -> bytes:
    """A small square of it. Never what was sent: that may carry more than the picture."""
    try:
        raw = base64.b64decode(sent, validate=True)
        async with _AT_ONCE:
            ((image, _, _),) = await draw("face", raw, seconds=_SECONDS)
    except (binascii.Error, Undrawable) as e:
        raise Problem(
            422, "not_a_picture", "This could not be read as a picture. Choose a JPEG, PNG or WebP",
            field="picture",
        ) from e  # fmt: skip
    return image


async def put(tx: Tx, user_id: UUID, image: bytes) -> str:
    await tx.run(
        "INSERT INTO identity.picture (user_id, image) VALUES (:who, :image)"
        " ON CONFLICT (user_id) DO UPDATE SET image = excluded.image, changed_at = now()",
        who=user_id, image=image,
    )  # fmt: skip
    return _address(image)


async def remove(tx: Tx, user_id: UUID) -> None:
    await tx.run("DELETE FROM identity.picture WHERE user_id = :who", who=user_id)


async def own(tx: Tx, user_id: UUID) -> str | None:
    image = await tx.value("SELECT image FROM identity.picture WHERE user_id = :who", who=user_id)
    return _address(image) if image is not None else None


async def of(tx: Tx, ids: Collection[UUID]) -> list[PersonPicture]:
    """Of those who are in the organization now. Whoever left takes theirs along."""
    rows = await tx.all(
        "SELECT p.user_id, p.image FROM identity.membership m"
        " JOIN identity.picture p ON p.user_id = m.user_id"
        " WHERE m.org_id = :org AND m.user_id = ANY(:ids) AND m.ended_at IS NULL"
        " ORDER BY p.user_id",
        org=org_of(tx), ids=list(ids),
    )  # fmt: skip
    return [PersonPicture(user_id=r.user_id, picture=_address(r.image)) for r in rows]
