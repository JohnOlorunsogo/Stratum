"""Where the bytes of files are. Any storage that speaks S3.

Every request, from here or from a browser, goes through a signed link that names one thing to do
and stops working soon. A browser never gets a key."""

import asyncio
import re
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from html import escape, unescape
from typing import Any
from urllib.parse import quote, unquote

import botocore.session
import httpx
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from opentelemetry.instrumentation.utils import suppress_instrumentation

from core.kit.config import Settings
from core.kit.logs import log


class StorageError(Exception):
    """The storage refused or did not answer. Its message never holds a link."""


class Missing(StorageError):
    pass


@dataclass(frozen=True)
class Part:
    number: int
    size: int
    tag: str


def _tag(xml: str, name: str) -> str:
    found = re.search(f"<{name}>(.*?)</{name}>", xml, re.DOTALL)
    return unescape(found[1]) if found else ""


class Storage:
    def __init__(self, s: Settings) -> None:
        self._bucket = s.storage_bucket
        self._origins = s.web_origins
        session = botocore.session.get_session()

        def client(url: str) -> Any:
            return session.create_client(
                "s3",
                region_name=s.storage_region,
                endpoint_url=url,
                aws_access_key_id=s.storage_key_id,
                aws_secret_access_key=s.storage_key_secret,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},
                    connect_timeout=5,
                    read_timeout=10,
                ),
            )

        # A signature covers the address, and browsers may reach the storage by another one
        self._inside = client(s.storage_url)
        self._outside = client(s.storage_public_url or s.storage_url)
        self._http = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5))

    async def close(self) -> None:
        await self._http.aclose()

    def _sign(self, client: Any, method: str, key: str | None, seconds: int, **more: Any) -> str:
        about = {"Bucket": self._bucket} | ({"Key": key} if key is not None else {})
        link: str = client.generate_presigned_url(method, Params=about | more, ExpiresIn=seconds)
        return link

    @asynccontextmanager
    async def _ask(
        self, verb: str, method: str, key: str | None, *, content: bytes | None = None,
        headers: Mapping[str, str] | None = None, **more: Any,
    ) -> AsyncIterator[httpx.Response]:  # fmt: skip
        link = self._sign(self._inside, method, key, 300, **more)
        # Not traced: the link is a key for as long as it lasts
        with suppress_instrumentation():
            try:
                async with self._http.stream(
                    verb, link, content=content, headers=headers
                ) as answer:
                    if answer.status_code == 404:
                        raise Missing(f"{method}: not found")
                    if answer.status_code >= 300:
                        code = _tag((await answer.aread()).decode(errors="replace"), "Code")
                        raise StorageError(f"{method}: {answer.status_code} {code}")
                    yield answer
            except httpx.HTTPError as e:
                raise StorageError(f"{method}: {type(e).__name__}") from None

    async def _say(self, verb: str, method: str, key: str | None, **more: Any) -> str:
        async with self._ask(verb, method, key, **more) as answer:
            text = (await answer.aread()).decode()
        # It can answer 200 and still have failed
        if "<Error>" in text[:200]:
            raise StorageError(f"{method}: {_tag(text, 'Code')}")
        return text

    # --- in parts, by a browser ---

    async def begin(self, key: str) -> str:
        """The handle of a new upload."""
        return _tag(await self._say("POST", "create_multipart_upload", key), "UploadId")

    def part_link(self, key: str, handle: str, number: int, size: int, seconds: int) -> str:
        """For one part of exactly this size."""
        return self._sign(
            self._outside, "upload_part", key, seconds,
            UploadId=handle, PartNumber=number, ContentLength=size,
        )  # fmt: skip

    async def send_part(self, key: str, handle: str, number: int, content: bytes) -> Part:
        """From here."""
        async with self._ask(
            "PUT", "upload_part", key, content=content, UploadId=handle, PartNumber=number
        ) as answer:
            return Part(number, len(content), answer.headers["etag"])

    async def parts(self, key: str, handle: str) -> list[Part]:
        """Those that arrived whole."""
        found: list[Part] = []
        after = 0
        while True:
            xml = await self._say(
                "GET", "list_parts", key, UploadId=handle, PartNumberMarker=after, MaxParts=1000
            )
            found += [
                Part(int(_tag(p, "PartNumber")), int(_tag(p, "Size")), _tag(p, "ETag"))
                for p in re.findall(r"<Part>.*?</Part>", xml, re.DOTALL)
            ]
            if _tag(xml, "IsTruncated") != "true" or not found:
                return found
            after = found[-1].number

    async def finish(self, key: str, handle: str, parts: Sequence[Part]) -> None:
        listed = "".join(
            f"<Part><PartNumber>{p.number}</PartNumber><ETag>{escape(p.tag)}</ETag></Part>"
            for p in parts
        )
        body = f"<CompleteMultipartUpload>{listed}</CompleteMultipartUpload>"
        await self._say(
            "POST", "complete_multipart_upload", key, UploadId=handle, content=body.encode()
        )

    async def drop(self, key: str, handle: str | None = None) -> None:
        """Erase it, or what arrived of an upload. Fine if it is gone already."""
        try:
            if handle:
                await self._say("DELETE", "abort_multipart_upload", key, UploadId=handle)
            else:
                await self._say("DELETE", "delete_object", key)
        except Missing:
            pass

    # --- whole ---

    async def put(self, key: str, content: bytes, kind: str) -> None:
        await self._say(
            "PUT", "put_object", key, content=content, headers={"content-type": kind},
            ContentType=kind,
        )  # fmt: skip

    async def erase_below(self, start: str) -> int:
        """Everything whose key begins with this, and uploads under way. Returns how many files."""

        def name(xml: str) -> str:
            # The listing is asked for in this form, so that no key can break it
            return unquote(unescape(_tag(xml, "Key")))

        done: set[str] = set()
        while True:
            found = await self._say("GET", "list_objects_v2", None, Prefix=start, MaxKeys=500)
            keys = [name(k) for k in re.findall(r"<Key>[^<]*</Key>", found)]
            if not keys:
                break
            if done.issuperset(keys):
                raise StorageError("delete_object: they are still there")
            for i in range(0, len(keys), 10):
                await asyncio.gather(*(self.drop(k) for k in keys[i : i + 10]))
            done.update(keys)
        found = await self._say("GET", "list_multipart_uploads", None, Prefix=start)
        for upload in re.findall(r"<Upload>.*?</Upload>", found, re.DOTALL):
            await self.drop(name(upload), _tag(upload, "UploadId"))
        return len(done)

    async def size(self, key: str) -> int | None:
        try:
            async with self._ask("HEAD", "head_object", key) as answer:
                return int(answer.headers["content-length"])
        except Missing:
            return None

    async def read(self, key: str, *, chunk: int = 2**18, at: int = 0) -> AsyncIterator[bytes]:
        headers = {"range": f"bytes={at}-"} if at else None
        async with self._ask("GET", "get_object", key, headers=headers) as answer:
            if at and answer.status_code != 206:
                raise StorageError("get_object: cannot begin in the middle")
            try:
                async for piece in answer.aiter_bytes(chunk):
                    yield piece
            except httpx.HTTPError as e:
                raise StorageError(f"get_object: {type(e).__name__}") from None

    async def read_on(self, key: str) -> AsyncIterator[bytes]:
        """For a long read: when the line breaks, it goes on from there."""
        got, failed = 0, 0
        while True:
            try:
                async for piece in self.read(key, at=got):
                    yield piece
                    got += len(piece)
                    failed = 0
                return
            except Missing:
                raise
            except StorageError:
                failed += 1
                if failed == 4:
                    raise
                await asyncio.sleep(2**failed)

    def download_link(self, key: str, name: str, seconds: int) -> str:
        """Always to be saved and never shown, whatever is in it."""
        plain = re.sub(r"[^\w .()-]", "_", name, flags=re.ASCII)
        return self._sign(
            self._outside, "get_object", key, seconds,
            ResponseContentType="application/octet-stream",
            ResponseContentDisposition=(
                f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"
            ),
        )  # fmt: skip

    def picture_link(self, key: str, seconds: int) -> str:
        """Only for pictures that were drawn here."""
        return self._sign(
            self._outside, "get_object", key, seconds, ResponseContentType="image/webp"
        )

    async def prepare(self) -> None:
        """Lets the app's pages send parts, and forgets uploads that nobody finished."""

        def set_up() -> None:
            self._inside.put_bucket_cors(
                Bucket=self._bucket,
                CORSConfiguration={
                    "CORSRules": [
                        {
                            "AllowedOrigins": self._origins,
                            "AllowedMethods": ["GET", "PUT"],
                            "AllowedHeaders": ["*"],
                            "MaxAgeSeconds": 3600,
                        }
                    ]
                },
            )

        try:
            await asyncio.to_thread(set_up)
        except (BotoCoreError, ClientError) as e:
            log.warning("the storage was not set up", extra={"error": type(e).__name__})
