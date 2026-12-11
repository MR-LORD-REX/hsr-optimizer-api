"""GET /api/availableLightcones response models."""
from __future__ import annotations

from .common import ApiModel
from .available_paths import PathEntry


class CatalogLightCone(ApiModel):
    id: str
    name: str
    icon: str
    rarity: int
    path: PathEntry
    unreleased: bool


class LightConeCatalogResponse(ApiModel):
    engineRevision: str
    dataVersion: str
    includeBeta: bool
    lightCones: list[CatalogLightCone]
