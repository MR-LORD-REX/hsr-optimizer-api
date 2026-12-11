"""GET /api/availableCharacters response models."""
from __future__ import annotations

from typing import Literal
from .common import ApiModel
from .available_paths import PathEntry
from .available_elements import ElementEntry


class CatalogCharacter(ApiModel):
    id: str
    baseId: str
    variant: str | None
    name: str
    icon: str
    rarity: int
    path: PathEntry
    element: ElementEntry
    unreleased: bool
    deprecated: bool
    supportedBenchmarkModes: list[Literal["dps", "buffer", "heal", "shield"]]
    defaultBenchmarkMode: Literal["dps", "buffer", "heal", "shield"] | None


class CharacterCatalogResponse(ApiModel):
    engineRevision: str
    dataVersion: str
    includeBeta: bool
    characters: list[CatalogCharacter]
