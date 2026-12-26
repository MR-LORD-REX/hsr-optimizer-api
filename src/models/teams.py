"""Configured teammate requests and effective teammate/set responses."""
from __future__ import annotations

from collections import Counter
from typing import Annotated, Literal, Self
from pydantic import Field, field_validator, model_validator
from .common import ApiModel, EngineId, RelicSetState


class ConfiguredTeammate(ApiModel):
    """Preset teammate buffs with explicit equipment set-effect selections.

    Null set IDs mean no selected teammate set effect, not an unknown inventory.
    """
    characterId: EngineId
    lightCone: EngineId | None = None
    characterEidolon: Annotated[int, Field(strict=True, ge=0, le=6)] = 0
    lightConeSuperimposition: Annotated[int, Field(strict=True, ge=1, le=5)] = 1
    relicSetId: EngineId | None
    ornamentSetId: EngineId | None
    relicSetState: RelicSetState | None = None

    @field_validator("characterId", "lightCone", "relicSetId", "ornamentSetId", mode="before")
    @classmethod
    def stringify_ids(cls, value: object) -> object:
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        return value


class EffectiveSetEffect(ApiModel):
    setId: str
    pieces: int
    icon: str | None = None
    selectorId: str
    state: RelicSetState | None = None
    source: Literal["default", "configured"]


class SelectedTeammateSet(ApiModel):
    """The selected modeled set effect, suitable for a teammate card label/icon."""
    id: str
    name: str
    icon: str
    pieces: Literal[2, 4]
    selectorId: str
    state: RelicSetState | None
    source: Literal["default", "configured"]


class EffectiveTeammate(ApiModel):
    characterId: str
    icon: str
    eidolon: int
    lightConeId: str | None
    lightConeIcon: str | None
    superimposition: int | None
    setEffects: list[EffectiveSetEffect]
    selectedRelicsSet: SelectedTeammateSet | None
    selectedPlanarSet: SelectedTeammateSet | None
    buffsSource: Literal["preset"] = "preset"

    @model_validator(mode="after")
    def ensure_selected_sets_match_effects(self) -> Self:
        selected = []
        for field, pieces in ((self.selectedRelicsSet, 4), (self.selectedPlanarSet, 2)):
            if field is None:
                continue
            if field.pieces != pieces:
                raise ValueError("Selected set piece count must agree with its relic/planar position.")
            selected.append((field.id, field.selectorId, field.state, field.pieces, field.source, field.icon))
        effects = [(effect.setId, effect.selectorId, effect.state, effect.pieces, effect.source, effect.icon) for effect in self.setEffects]
        if Counter(selected) != Counter(effects):
            raise ValueError("Selected relic/planar sets must identify the actual effective set selections.")
        return self
