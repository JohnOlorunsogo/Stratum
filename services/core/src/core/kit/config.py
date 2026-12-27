from functools import lru_cache
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_DB = "127.0.0.1:54329/core"


class Settings(BaseSettings):
    """Defaults suit the local stack. Hosted environments set CORE_* variables."""

    model_config = SettingsConfigDict(env_prefix="CORE_", env_file=".env", extra="ignore")

    env: Literal["local", "test", "staging", "production"] = "local"
    cell: int = 1
    database_url: str = f"postgresql+psycopg://core_app:dev_app@{LOCAL_DB}"
    relay_database_url: str = f"postgresql+psycopg://core_relay:dev_relay@{LOCAL_DB}"
    owner_database_url: str = f"postgresql+psycopg://core_owner:dev_owner@{LOCAL_DB}"
    valkey_url: str = "valkey://127.0.0.1:56380/0"
    openfga_url: str = "http://127.0.0.1:58080"
    openfga_store: str = "stratum"
    web_origins: list[str] = ["http://localhost:55173"]
    realtime_secret: str = "dev-realtime-secret"  # noqa: S105
    otlp_endpoint: str | None = "http://127.0.0.1:54318"
    # Of one person. The local stack allows more: several journeys at once share one sample person
    requests_a_minute: int = 600
    # The first key signs and encrypts; the others are still accepted, so keys can be changed
    secret_keys: list[str] = ["dev-secret-key"]
    # Where people open the app. Links in emails and passkeys are tied to it.
    web_url: str = "http://localhost:55173"
    smtp_url: str = "smtp://127.0.0.1:51025"
    # Sign-in with a provider is offered once its id and secret are set
    google_client_id: str = ""
    google_client_secret: str = ""
    google_issuer: str = "https://accounts.google.com"
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    microsoft_issuer: str = "https://login.microsoftonline.com/common/v2.0"
    mail_from: str = "Stratum <no-reply@stratum.test>"

    @model_validator(mode="after")
    def _no_dev_shortcuts_when_hosted(self) -> Self:
        if not self.secret_keys:
            raise ValueError("CORE_SECRET_KEYS must hold at least one key")
        if self.env in ("staging", "production"):
            if self.realtime_secret.startswith("dev-"):
                raise ValueError("CORE_REALTIME_SECRET must be set outside local and test")
            if any(k.startswith("dev-") or len(k) < 32 for k in self.secret_keys):
                raise ValueError("CORE_SECRET_KEYS needs keys of 32 or more random characters")
            if not self.web_url.startswith("https://"):
                raise ValueError("CORE_WEB_URL must use https outside local and test")
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.env in ("staging", "production")


@lru_cache
def settings() -> Settings:
    return Settings()
