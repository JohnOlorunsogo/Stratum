from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_STORAGE_KEY = "GK0123456789abcdef01234567"
LOCAL_SAML_KEY = "dev-saml-key"
PRICES = {"team_month", "team_year", "business_month", "business_year"}
LOCAL_DB = "127.0.0.1:54329/core"


class Box(BaseModel, extra="forbid"):
    """A computer with a model on our own network, and who may use it."""

    name: str = Field(min_length=1, max_length=100)
    # What comes before /chat/completions, or before /v1/messages
    address: str = Field(max_length=500)
    speaks: Literal["openai", "anthropic"] = "openai"
    organizations: frozenset[UUID]

    @field_validator("address")
    @classmethod
    def _plain(cls, address: str) -> str:
        parts = urlsplit(address)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.query
            or parts.fragment
        ):
            raise ValueError("needs an http or https address, without a name or password in it")
        return address.rstrip("/")


class Settings(BaseSettings):
    """Defaults suit the local stack. Hosted environments set CORE_* variables."""

    model_config = SettingsConfigDict(env_prefix="CORE_", env_file=".env", extra="ignore")

    env: Literal["local", "test", "staging", "production"] = "local"
    cell: int = 1
    database_url: str = f"postgresql+psycopg://core_app:dev_app@{LOCAL_DB}"
    relay_database_url: str = f"postgresql+psycopg://core_relay:dev_relay@{LOCAL_DB}"
    owner_database_url: str = f"postgresql+psycopg://core_owner:dev_owner@{LOCAL_DB}"
    # Only the operator console has this one
    operator_database_url: str = f"postgresql+psycopg://core_operator:dev_operator@{LOCAL_DB}"
    valkey_url: str = "valkey://127.0.0.1:56380/0"
    openfga_url: str = "http://127.0.0.1:58080"
    openfga_store: str = "stratum"
    # Whoever may write there decides who sees what, so hosted it asks who is there
    openfga_key: str = ""
    web_origins: list[str] = ["http://localhost:55173"]
    realtime_secret: str = "dev-realtime-secret"  # noqa: S105
    otlp_endpoint: str | None = "http://127.0.0.1:54318"
    # Where Core and Background say how they are doing. Not for the outside
    metrics_port: int | None = None
    # Of one person. The local stack allows more: several journeys at once share one sample person
    requests_a_minute: int = 600
    # The first key signs and encrypts; the others are still accepted, so keys can be changed
    secret_keys: list[str] = ["dev-secret-key"]
    # Where people open the app. Links in emails and passkeys are tied to it.
    web_url: str = "http://localhost:55173"
    # Where operators open their console: an address of its own, on a network of its own
    console_url: str = "http://localhost:55175"
    # The console built for browsers, when the console serves it itself
    console_files: str = ""
    # Keys that leave the device through someone's cloud account are not hardware keys
    console_takes_synced_keys: bool = False
    # A file with the root certificates of the makers whose keys count, as PEM. The key proves
    # that it comes from one of them
    console_key_roots: str = ""
    support_email: str = "support@stratum.test"
    smtp_url: str = "smtp://127.0.0.1:51025"
    # Sign-in with a provider is offered once its id and secret are set
    google_client_id: str = ""
    google_client_secret: str = ""
    google_issuer: str = "https://accounts.google.com"
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    microsoft_issuer: str = "https://login.microsoftonline.com/common/v2.0"
    # Polis, which speaks SAML for us. Hosted, SAML is offered once its key is set. Browsers reach
    # it at the public address, which must not be the app's: it shows pages of its own
    saml_url: str = "http://127.0.0.1:55225"
    saml_public_url: str = "http://localhost:55225"
    saml_key: str = LOCAL_SAML_KEY
    # Files. Any storage that speaks S3; the keys below open only the local one
    storage_url: str = "http://127.0.0.1:53900"
    # If browsers reach it by another address. Never the address of the app: what people upload
    # must not share its origin
    storage_public_url: str = ""
    storage_region: str = "local"
    storage_bucket: str = "files"
    storage_key_id: str = LOCAL_STORAGE_KEY
    storage_key_secret: str = "0123456789abcdef" * 4
    # clamd, which looks for viruses, and Gotenberg, which turns office documents into pages.
    # Neither may be reachable from outside
    scanner: str = "127.0.0.1:53310"
    # The most that clamd takes at once. Larger files go in parts
    scan_at_once: int = 1900 * 2**20
    office_url: str = "http://127.0.0.1:53030"
    # Pushes to phones. Each works once its key is set: the .p8 file from Apple, and the service
    # account of a Firebase project as JSON
    apns_key: str = ""
    apns_key_id: str = ""
    apns_team_id: str = ""
    apns_topic: str = "app.stratum.mobile"
    apns_url: str = "https://api.push.apple.com"
    apns_sandbox_url: str = "https://api.sandbox.push.apple.com"
    fcm_account: str = ""
    fcm_url: str = "https://fcm.googleapis.com"
    # Selling. Without a key there is nothing to buy, and no trial ends. The prices are those made
    # in Stripe, by plan and how often it is paid, as in PRICES
    stripe_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_prices: dict[str, str] = {}
    # Prices that are no longer sold but still paid by some, with the plan each stands for, such
    # as {"price_123": "team_year"}
    stripe_old_prices: dict[str, str] = {}
    stripe_url: str = "https://api.stripe.com"
    mail_from: str = "Stratum <no-reply@stratum.test>"
    # Models on our own network, which no customer could reach by typing an address. Each names the
    # organizations that may use it; they see its name and never its address
    ai_near: list[Box] = []

    @field_validator("ai_near")
    @classmethod
    def _names_of_their_own(cls, boxes: list[Box]) -> list[Box]:
        if len({b.name for b in boxes}) < len(boxes):
            raise ValueError("Two boxes in CORE_AI_NEAR have the same name")
        return boxes

    @model_validator(mode="after")
    def _all_it_takes_to_sell(self) -> Self:
        if self.sells and not (self.stripe_webhook_secret and self.stripe_prices.keys() == PRICES):
            raise ValueError(f"To sell, set CORE_STRIPE_WEBHOOK_SECRET and _PRICES: {PRICES}")
        if not set(self.stripe_old_prices.values()) <= PRICES:
            raise ValueError(f"CORE_STRIPE_OLD_PRICES may name only {PRICES}")
        if self.env == "production" and self.stripe_key.startswith(("sk_test_", "rk_test_")):
            raise ValueError("CORE_STRIPE_KEY is a test key, which takes no money")
        return self

    @model_validator(mode="after")
    def _no_dev_shortcuts_when_hosted(self) -> Self:
        if not self.secret_keys:
            raise ValueError("CORE_SECRET_KEYS must hold at least one key")
        if self.env in ("staging", "production"):
            if self.realtime_secret.startswith("dev-") or len(self.realtime_secret) < 32:
                raise ValueError("CORE_REALTIME_SECRET must be set outside local and test")
            if any(k.startswith("dev-") or len(k) < 32 for k in self.secret_keys):
                raise ValueError("CORE_SECRET_KEYS needs keys of 32 or more random characters")
            if self.storage_key_id == LOCAL_STORAGE_KEY:
                raise ValueError("CORE_STORAGE_KEY_ID and _SECRET must be set outside local")
            storage = urlsplit(self.storage_public_url or self.storage_url)
            if storage.scheme != "https" or storage.hostname == urlsplit(self.web_url).hostname:
                raise ValueError("Files need an https address of their own, apart from the app's")
            polis = urlsplit(self.saml_public_url)
            if self.offers_saml and (
                polis.scheme != "https" or polis.hostname == urlsplit(self.web_url).hostname
            ):
                raise ValueError("SAML needs an https address of its own, apart from the app's")
            if self.sells and not self.stripe_url.startswith("https://"):
                raise ValueError("CORE_STRIPE_URL must use https outside local and test")
            console = urlsplit(self.console_url)
            if console.hostname == urlsplit(self.web_url).hostname:
                raise ValueError("The operator console needs an address apart from the app's")
            if not self.web_url.startswith("https://"):
                raise ValueError("CORE_WEB_URL must use https outside local and test")
        return self

    @property
    def offers_saml(self) -> bool:
        return self.env in ("local", "test") or self.saml_key not in ("", LOCAL_SAML_KEY)

    @property
    def sells(self) -> bool:
        return bool(self.stripe_key)

    @property
    def secure_cookies(self) -> bool:
        return self.env in ("staging", "production")


@lru_cache
def settings() -> Settings:
    return Settings()
