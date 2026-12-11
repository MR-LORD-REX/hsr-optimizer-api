"""GET /api/availableSets response and selectable-effect models."""
from __future__ import annotations

from typing import Literal
from .common import ApiModel, RelicSetState, SetCategory


class SetEffectOption(ApiModel):
    selectorId: str
    state: RelicSetState | None
    label: str
    assumedPieces: Literal[2, 4]
    nonstackable: bool


class CatalogSet(ApiModel):
    id: str
    name: str
    category: SetCategory
    icon: str
    teammateSelectable: bool
    teammateOptions: list[SetEffectOption]


class SetsResponse(ApiModel):
    engineRevision: str
    dataVersion: str
    category: Literal["all", "relic", "ornament"]
    sets: list[CatalogSet]
