"""What notification gives to a whole export, which is nothing."""

from core.kit.db import Module
from core.kit.taking import Taking

_OWN = "Each person's own notifications, and how they want them"

TAKING = Taking(
    Module.NOTIFICATION,
    (),
    {"notice": _OWN, "choice": _OWN, "person": _OWN, "delivery": "Whether emails arrived"},
)
