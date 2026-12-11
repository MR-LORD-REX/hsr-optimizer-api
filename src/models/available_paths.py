"""GET /api/availablePaths response models."""
from __future__ import annotations

from .common import ApiModel


class PathEntry(ApiModel):
    id: str
    name: str
    icon: str


class PathsResponse(ApiModel):
    dataVersion: str
    paths: list[PathEntry]
