"""What AI gives to a whole export."""

from core.kit.db import Module
from core.kit.taking import Taking

TAKING = Taking(
    Module.AI,
    (),
    {
        "setting": "Whether AI is on. The audit log says who switched it, and when",
        "stop": "Our own switch for AI, the same for everyone",
    },
)
