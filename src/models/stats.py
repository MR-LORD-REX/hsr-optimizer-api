"""Canonical combat and changed-stat response objects."""
from __future__ import annotations

import math
from typing import Self
from pydantic import model_validator
from .common import ApiModel, EngineId


class StatValue(ApiModel):
    """A battle stat using the same property keys and display shape as hoyo-py.

    In combatStats, base_value is the provider's pre-combat total. Fribbels
    supplies missing totals and recalculates all totals when the light cone
    or superimposition changes. added_value is the signed change, or zero.
    value and formatted_value give the simulated total. Percentages use ratios.
    In primaryActionStats, base_value and added_value are null.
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
    """Every changed combat stat carries its nonzero added_value as delta_value."""
    delta_value: float

    @model_validator(mode="after")
    def ensure_changed_stat(self) -> Self:
        if self.delta_value == 0:
            raise ValueError("deltaStats must omit unchanged stats.")
        return self
