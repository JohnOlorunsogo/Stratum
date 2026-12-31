"""What people can ask of AI today."""

from core.ai.features import Feature
from core.ai.status_draft import STATUS_DRAFT

FEATURES: dict[str, Feature] = {f.name: f for f in (STATUS_DRAFT,)}
