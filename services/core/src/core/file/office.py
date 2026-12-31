"""Office documents as PDF, by LibreOffice, in a container that reaches nothing."""

import io

import httpx

from core.file.kinds import ending
from core.kit.config import settings


class Refused(Exception):
    """It would be refused again."""

    def __init__(self, said: str, *, locked: bool) -> None:
        super().__init__(f"the converter refused it: {said}")
        self.locked = locked


async def as_pdf(name: str, raw: bytes, *, pages: int, seconds: float) -> bytes:
    """Its first pages."""
    async with httpx.AsyncClient(timeout=seconds) as http:
        answer = await http.post(
            f"{settings().office_url}/forms/libreoffice/convert",
            # Its name says nothing there but the ending, which tells what to read it as
            files={"files": (f"document.{ending(name)}", io.BytesIO(raw))},
            data={"nativePages": f"1-{pages}"},
        )
    if answer.status_code in (400, 409, 422):
        raise Refused(f"{answer.status_code} {answer.text[:200]}", locked="password" in answer.text)
    answer.raise_for_status()
    return answer.content
