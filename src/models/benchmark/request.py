"""POST /api/benchmark request and source-envelope models."""
from __future__ import annotations

from typing import Annotated, Literal, Self
from hoyo import __version__ as HOYO_PY_VERSION
from hoyo.core.models import ResponseMeta
from hoyo.games.hsr.models.character import Character
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator
from ..common import ApiModel, EngineId, ScoringMode
from ..teams import ConfiguredTeammate


class FetchCharacterEnvelope(BaseModel):
    """Whole fetch_character().model_dump(mode='json'), for either provider.

    Player fields are retained for envelope compatibility and never sent to the engine.
    Extra envelope fields permit Enka ttl/region/scope and future non-build metadata.
    """
    model_config = ConfigDict(
        extra="allow",
        hide_input_in_errors=True,
        json_schema_extra={"x-hoyo-py-version": HOYO_PY_VERSION},
    )
    meta: ResponseMeta
    uid: str
    player: dict[str, JsonValue]
    character: Character

    @model_validator(mode="before")
    @classmethod
    def bound_build_collections(cls, value: object) -> object:
        """Bound error amplification before parsing the SDK's retained native fields.

        The SDK permits arbitrary provider additions. These generous bounds apply
        only to known build collections and both accepted upstream aliases.
        """
        if not isinstance(value, dict) or not isinstance(value.get("character"), dict):
            return value
        character = value["character"]

        def bound(mapping: dict[str, object], fields: tuple[str, ...], maximum: int) -> None:
            for field in fields:
                entries = mapping.get(field)
                if isinstance(entries, (list, dict)) and len(entries) > maximum:
                    raise ValueError(f"Build collection {field} exceeds the supported size.")

        bound(character, ("relics", "relicList", "eidolons"), 6)
        bound(character, ("traces", "skillTreeList", "special_skills", "series_skill", "extra_eidolons"), 256)
        bound(character, ("affinitive_eidolons", "exRankList"), 32)
        bound(character, ("stats",), 128)
        bound(character, ("issues",), 64)
        for field in ("relics", "relicList"):
            for relic in character.get(field, []) if isinstance(character.get(field), list) else []:
                if isinstance(relic, dict):
                    bound(relic, ("stats", "props"), 5)
                    bound(relic, ("sub_affix_list", "subAffixList", "sub_stats", "reported_roll_counts"), 4)
                    if isinstance(relic.get("_flat"), dict):
                        bound(relic["_flat"], ("props",), 5)
        for field in ("light_cone", "equipment"):
            light_cone = character.get(field)
            if isinstance(light_cone, dict):
                bound(light_cone, ("stats", "props"), 128)
        meta = value.get("meta")
        if isinstance(meta, dict):
            bound(meta, ("issues",), 64)
        return value


class CustomMain(ApiModel):
    """Overrides applied to the submitted build before every reference simulation.

    All fields are explicit. A null lightcone unequips it; its otherwise unused
    superimposition must be one. The provider snapshot remains immutable.
    """
    eidolon: Annotated[int, Field(strict=True, ge=0, le=6)]
    lightcone: EngineId | None
    superimposition: Annotated[int, Field(strict=True, ge=1, le=5)]

    @field_validator("lightcone", mode="before")
    @classmethod
    def stringify_id(cls, value: object) -> object:
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        return value

    @model_validator(mode="after")
    def ensure_unequipped_rank(self) -> Self:
        if self.lightcone is None and self.superimposition != 1:
            raise ValueError("An unequipped light cone requires superimposition=1.")
        return self


class BenchmarkRequest(ApiModel):
    schemaVersion: Literal[1] = 1
    mainCharacter: FetchCharacterEnvelope
    engineCharacterId: EngineId | None = None
    scoringMode: ScoringMode = "auto"
    team: Annotated[list[ConfiguredTeammate], Field(min_length=3, max_length=3)] | None = None
    customMain: CustomMain | None = None
