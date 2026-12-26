from functools import lru_cache
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_DB = "127.0.0.1:54329/core"


class Settings(BaseSettings):
    """Defaults suit the local stack. Hosted environments set CORE_* variables."""

    model_config = SettingsConfigDict(env_prefix="CORE_", extra="ignore")

    env: Literal["local", "test", "staging", "production"] = "local"
    cell: int = 1
    database_url: str = f"postgresql+psycopg://core_app:dev_app@{LOCAL_DB}"
    relay_database_url: str = f"postgresql+psycopg://core_relay:dev_relay@{LOCAL_DB}"
    owner_database_url: str = f"postgresql+psycopg://core_owner:dev_owner@{LOCAL_DB}"
    valkey_url: str = "valkey://127.0.0.1:56380/0"
    openfga_url: str = "http://127.0.0.1:58080"
    openfga_store: str = "delivery-platform"
    web_origins: list[str] = ["http://localhost:55173"]
    realtime_secret: str = "dev-realtime-secret"  # noqa: S105
    otlp_endpoint: str | None = "http://127.0.0.1:54318"
    dev_sign_in: bool = True

    @model_validator(mode="after")
    def _no_dev_shortcuts_when_hosted(self) -> Self:
        if self.env in ("staging", "production"):
            if self.dev_sign_in:
                raise ValueError("CORE_DEV_SIGN_IN must be false outside local and test")
            if self.realtime_secret.startswith("dev-"):
                raise ValueError("CORE_REALTIME_SECRET must be set outside local and test")
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.env in ("staging", "production")


@lru_cache
def settings() -> Settings:
    return Settings()
