"""Shared contract configuration, identifiers, and warning models."""
from __future__ import annotations

from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, StringConstraints

EngineId = Annotated[str, StringConstraints(min_length=1, max_length=64)]
ScoringMode = Literal["auto", "dps", "buffer", "heal", "shield"]
RelicSetState = Literal["oneStack", "twoStacks"]
SetCategory = Literal["relic", "ornament"]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, allow_inf_nan=False)


class Issue(ApiModel):
    code: str
    message: str
