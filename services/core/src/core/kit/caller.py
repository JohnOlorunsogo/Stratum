"""Where the current request comes from. Used for limits, the audit log and session lists."""

import re
from contextvars import ContextVar
from dataclasses import dataclass
from ipaddress import IPv6Address, ip_address


@dataclass(frozen=True)
class Caller:
    ip: str | None = None
    agent: str | None = None
    # The name of the API key, when it is a program
    key: str | None = None

    @property
    def device(self) -> str | None:
        if self.key is not None:
            return f"API key “{self.key}”"
        return device_name(self.agent) if self.agent else None

    @property
    def network(self) -> str:
        """What to count attempts by. One home or office usually holds a whole IPv6 /64."""
        try:
            address = ip_address(self.ip or "")
        except ValueError:
            return "unknown"
        if isinstance(address, IPv6Address) and address.ipv4_mapped is None:
            return str(IPv6Address(int(address) >> 64 << 64))
        return str(address)


current_caller: ContextVar[Caller] = ContextVar("current_caller", default=Caller())  # noqa: B039

_BROWSERS = (
    ("Stratum app", r"^Stratum/"),
    ("Edge", r"Edg(e|A|iOS)?/"),
    ("Opera", r"OPR/"),
    ("Samsung Internet", r"SamsungBrowser/"),
    ("Firefox", r"(Firefox|FxiOS)/"),
    ("Chrome", r"(Chrome|CriOS)/"),
    ("Safari", r"Version/.* Safari/"),
)
_SYSTEMS = (
    ("iPhone", r"iPhone"),
    ("iPad", r"iPad"),
    ("Android", r"Android"),
    ("Windows", r"Windows"),
    ("macOS", r"Macintosh"),
    ("ChromeOS", r"CrOS"),
    ("Linux", r"Linux"),
)


def device_name(user_agent: str | None) -> str:
    """A name a person recognizes, such as "Chrome on macOS"."""
    seen = user_agent or ""
    browser = next((n for n, p in _BROWSERS if re.search(p, seen)), "Unknown browser")
    system = next((n for n, p in _SYSTEMS if re.search(p, seen)), None)
    return f"{browser} on {system}" if system else browser
