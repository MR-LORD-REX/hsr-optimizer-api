"""GET /api/availableStats response models."""
from __future__ import annotations

from typing import Literal
from .common import ApiModel


class CatalogStat(ApiModel):
    id: str
    name: str
    unit: Literal["flat", "ratio"]
    icon: str


class StatsResponse(ApiModel):
    dataVersion: str
    stats: list[CatalogStat]
