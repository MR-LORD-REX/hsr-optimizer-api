"""GET /api/capabilities response model."""
from __future__ import annotations

from typing import Literal
from .common import ApiModel


class CapabilitiesResponse(ApiModel):
    schemaVersion: Literal[1] = 1
    engineRevision: str
    dataVersion: str
    assumptionsVersion: str
    sourceSchemas: dict[Literal["enka", "hoyolab"], list[int]]
    scoringModes: list[Literal["dps", "buffer", "heal", "shield"]]
    teamModes: list[Literal["default", "configured"]]
    normalizationPolicies: list[Literal["fribbels_max"]]
    maxTeammates: Literal[3] = 3
    customMainSupported: Literal[True] = True
    customTeammateStatsSupported: Literal[False] = False
    mainCharacterLevelPolicy: Literal["max"] = "max"
    mainCharacterTracePolicy: Literal["max"] = "max"
