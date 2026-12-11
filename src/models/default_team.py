"""GET /api/getDefaultTeam response model."""
from __future__ import annotations

from typing import Literal
from .common import ApiModel
from .teams import ConfiguredTeammate, EffectiveTeammate


class DefaultTeamResponse(ApiModel):
    characterId: str
    engineRevision: str
    dataVersion: str
    selectedMode: Literal["dps", "buffer", "heal", "shield"] | None
    supportedModes: list[Literal["dps", "buffer", "heal", "shield"]]
    available: bool
    reason: str | None
    teammates: list[EffectiveTeammate]
    configuredTeam: list[ConfiguredTeammate]
