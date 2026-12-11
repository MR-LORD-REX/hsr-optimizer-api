"""GET /api/availableElements response models."""
from __future__ import annotations

from .common import ApiModel


class ElementEntry(ApiModel):
    id: str
    name: str
    icon: str


class ElementsResponse(ApiModel):
    dataVersion: str
    elements: list[ElementEntry]
