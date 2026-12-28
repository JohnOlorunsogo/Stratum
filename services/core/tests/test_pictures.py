"""The picture of a person: who may set it, who sees it, and what is kept of the file."""

import base64
import io
from typing import Any

import httpx
import pytest
from PIL import Image

from core.identity import pictures
from core.kit.db import Module
from tests.world import Org, Person, World, said

PLACE = "Taken at 52.37 north"


def photo(size: tuple[int, int] = (400, 300), kind: str = "JPEG", color: str = "red") -> bytes:
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = PLACE
    # Turned by a quarter, as phones say it
    exif[0x0112] = 6
    more = {"exif": exif} if kind == "JPEG" else {}
    Image.new("RGB", size, color).save(out, kind, **more)
    return out.getvalue()


async def send(who: Person, raw: bytes) -> httpx.Response:
    body = {"picture": base64.b64encode(raw).decode()}
    return await who.http.put("/v1/me/picture", json=body)


async def seen(by: Person, org: Org, *whose: Person) -> dict[str, str]:
    r = await by.http.get(f"{org.path}/pictures", params={"ids": [str(p.id) for p in whose]})
    assert r.status_code == 200, r.text
    return {p["user_id"]: p["picture"] for p in r.json()}


def opened(address: str) -> Any:
    head, _, rest = address.partition(",")
    assert head == "data:image/webp;base64"
    raw = base64.b64decode(rest)
    assert PLACE.encode() not in raw
    return Image.open(io.BytesIO(raw))


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
async def test_a_small_square_of_it_is_kept_and_nothing_else(world: World, kind: str) -> None:
    who = await world.person()
    r = await send(who, photo(kind=kind))
    assert r.status_code == 200, r.text
    image = opened(r.json()["picture"])
    assert (image.format, image.size) == ("WEBP", (192, 192))
    assert not image.getexif()
    assert (await who.http.get("/v1/me")).json()["picture"] == r.json()["picture"]


async def test_colleagues_see_it_and_nobody_else(world: World) -> None:
    org, other = await world.org("Has faces"), await world.org("Sees none")
    who = await world.join(org)
    assert await seen(org.owner, org, who) == {}
    mine = (await send(who, photo())).json()["picture"]
    assert await seen(org.owner, org, who, org.member) == {str(who.id): mine}
    # Not from an organization they are not in
    assert await seen(other.owner, other, who) == {}

    newer = (await send(who, photo(color="blue"))).json()["picture"]
    assert newer != mine
    assert await seen(org.owner, org, who) == {str(who.id): newer}
    assert (await who.http.delete("/v1/me/picture")).status_code == 204
    assert await seen(org.owner, org, who) == {}
    assert (await who.http.get("/v1/me")).json()["picture"] is None


async def test_it_leaves_with_the_person(world: World) -> None:
    org = await world.org("Left behind")
    who = await world.join(org)
    await send(who, photo())
    r = await org.owner.http.delete(f"{org.path}/members/{who.id}")
    assert r.status_code == 204, r.text
    assert await seen(org.owner, org, who) == {}


async def test_clients_see_only_who_writes_to_them(world: World) -> None:
    org = await world.org("Faces for clients")
    kim = await world.join(org, "guest", "client")
    for p in (org.owner, org.member, kim):
        assert (await send(p, photo())).status_code == 200
    talk = f"{org.path}/portal/projects/{org.project['id']}/comments"
    r = await kim.http.post(talk, json={"body": said("Hello")})
    assert r.status_code == 201, r.text
    r = await org.owner.http.post(
        f"{org.path}/comments",
        json={"project_id": org.project["id"], "body": said("Welcome"), "audience": "client"},
    )
    assert r.status_code == 201, r.text
    page = (await kim.http.get(talk)).json()
    assert {p["user_id"] for p in page["pictures"]} == {str(kim.id), str(org.owner.id)}
    assert {t["author_id"] for t in page["items"]} == {str(kim.id), str(org.owner.id)}
    # The list of everyone is not theirs to ask
    r = await kim.http.get(f"{org.path}/pictures", params={"ids": [str(org.member.id)]})
    assert r.status_code == 404


async def test_what_is_no_picture_is_refused(world: World) -> None:
    who = await world.person()
    drawing = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    for raw in (b"", b"Not a picture", drawing, photo()[:200]):
        r = await send(who, raw)
        assert (r.status_code, r.json()["code"]) == (422, "not_a_picture"), raw
    r = await who.http.put("/v1/me/picture", json={"picture": "%%%"})
    assert r.json()["code"] == "not_a_picture"
    r = await who.http.put("/v1/me/picture", json={"picture": "A" * (pictures.LARGEST + 1)})
    assert (r.status_code, r.json()["code"]) == (422, "invalid_request")
    assert (await who.http.get("/v1/me")).json()["picture"] is None


async def test_not_without_end(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pictures, "CHANGES", pictures.Rule("picture-test", 2, 3600))
    who = await world.person()
    answers = [(await send(who, photo())).status_code for _ in range(3)]
    assert answers == [200, 200, 429]


async def test_a_copy_has_it_and_a_deletion_ends_it(world: World) -> None:
    org = await world.org("Forgets faces")
    who = await world.join(org)
    mine = (await send(who, photo())).json()["picture"]
    r = await who.http.get("/v1/me/copy")
    assert r.status_code == 200, r.text
    (kept,) = r.json()["picture"]
    assert mine == f"data:{kept['kind']};base64,{kept['base64']}"
    r = await who.http.post("/v1/me/deletion", json={"email": who.email})
    assert r.status_code == 204, r.text
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        left = await tx.value(
            "SELECT count(*) FROM identity.picture WHERE user_id = :who", who=who.id
        )
    assert left == 0
