"""Things made once per process and handed to requests and readers."""

from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, Request

from core.kit.authz import Authz
from core.kit.config import settings
from core.kit.db import Database


@dataclass
class Runtime:
    db: Database
    authz: Authz

    @classmethod
    async def start(cls) -> Runtime:
        s = settings()
        runtime = cls(Database(s.database_url), Authz(s.openfga_url, s.openfga_store))
        await runtime.authz.start()
        return runtime

    async def close(self) -> None:
        await self.authz.close()
        await self.db.close()


def _runtime(request: Request) -> Runtime:
    return cast(Runtime, request.app.state.runtime)


Run = Annotated[Runtime, Depends(_runtime)]
