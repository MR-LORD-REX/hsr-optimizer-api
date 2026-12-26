"""Canonical combat and changed-stat response objects."""
from __future__ import annotations

import math
from typing import Self
from pydantic import model_validator
from .common import ApiModel, EngineId


class StatValue(ApiModel):
    """A battle stat using the same property keys and display shape as hoyo-py.

    Percentages remain ratios. base_value is the engine's native base component,
    while added_value contains equipment and combat additions. A source/entity
    whose decomposition is unavailable must use null rather than invent a base.
    """
    type: EngineId
    base_value: float | None
    added_value: float | None
    value: float
    name: str
    icon: str
    is_percentage: bool
    formatted_value: str

    @model_validator(mode="after")
    def ensure_stat_components(self) -> Self:
        if self.base_value is not None and self.added_value is not None:
            if not math.isclose(self.base_value + self.added_value, self.value, rel_tol=1e-8, abs_tol=1e-6):
                raise ValueError("base_value plus added_value must equal the stat value.")
        return self


class DeltaStatValue(StatValue):
    """Changed battle stat plus its signed change from the effective native build.

    value is the battle total; delta_value is battle minus out-of-combat value.
    The reference uses effective customMain overrides and Fribbels normalization,
    not rounded source totals or the pre-override character.
    """
    delta_value: float

    @model_validator(mode="after")
    def ensure_changed_stat(self) -> Self:
        if self.delta_value == 0:
            raise ValueError("deltaStats must omit unchanged stats.")
        return self
