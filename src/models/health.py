"""HTTP liveness and readiness response model."""
from __future__ import annotations

from typing import Literal
from .common import ApiModel


class HealthResponse(ApiModel):
    status: Literal["live", "ready", "unavailable"]
    readyWorkers: int | None = None
