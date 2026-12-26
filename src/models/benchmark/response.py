"""POST /api/benchmark result, score, relic, and main-configuration models."""
from __future__ import annotations

from typing import Annotated, Literal, Self
from pydantic import Field, model_validator
from ..common import ApiModel, Issue
from ..stats import StatValue, DeltaStatValue
from ..teams import EffectiveTeammate


class BreakpointFailure(ApiModel):
    statId: str
    severity: Literal["hard", "soft"]
    threshold: float
    actualValue: float
    unit: Literal["flat", "ratio"]
    penaltyEffect: Literal["zeroOutput", "scaled"]


class BreakpointStatus(ApiModel):
    hardPassed: bool
    failures: list[BreakpointFailure]

    @model_validator(mode="after")
    def ensure_consistent_hard_status(self) -> Self:
        has_hard_failure = any(failure.severity == "hard" for failure in self.failures)
        if self.hardPassed == has_hard_failure:
            raise ValueError("hardPassed must agree with the reported hard breakpoint failures.")
        return self


class BenchmarkValues(ApiModel):
    mode: Literal["dps", "buffer", "heal", "shield"]
    metric: str
    unit: Literal["damage", "healing", "shield", "flat", "ratio"]
    actualValue: float = Field(description="Mode output after the engine scoring function and breakpoint penalties.")
    rawOutputValue: float | None = Field(None, description="Optional mode output before scoring penalties; damage can remain positive when actualValue is zero.")
    baselineValue: float
    benchmarkValue: float
    perfectionValue: float
    scorePercent: float | None
    grade: str | None
    eligibility: Literal["eligible", "penalized", "failedBreakpoint", "notScoreable"]
    breakpointStatus: BreakpointStatus
    effectiveSpeedTarget: float | None
    rawScorePercent: float | None = Field(None, description="Optional raw normalization diagnostic, never the displayed public benchmark score.")
    unavailableReason: str | None = None

    @model_validator(mode="after")
    def ensure_public_score_consistency(self) -> Self:
        has_zero_failure = any(failure.penaltyEffect == "zeroOutput" for failure in self.breakpointStatus.failures)
        has_scaled_failure = any(failure.penaltyEffect == "scaled" for failure in self.breakpointStatus.failures)
        if self.benchmarkValue <= self.baselineValue and self.eligibility != "notScoreable":
            raise ValueError("An undefined normalization range must expose a non-scoreable result.")
        if self.eligibility == "failedBreakpoint":
            if not has_zero_failure or self.scorePercent != 0 or self.grade != "F" or self.unavailableReason != "hard-breakpoint":
                raise ValueError("A breakpoint with a zero-output penalty must expose public score 0/F and reason hard-breakpoint.")
        elif self.eligibility == "penalized":
            if has_zero_failure or not has_scaled_failure or self.scorePercent is None or self.grade is None or self.unavailableReason is not None:
                raise ValueError("A scaled breakpoint penalty must preserve the engine score/grade and report its failure.")
        elif self.eligibility == "notScoreable":
            if self.scorePercent is not None or self.grade is not None or not self.unavailableReason:
                raise ValueError("A non-scoreable result must expose null score/grade and an explicit reason.")
        else:
            if self.breakpointStatus.failures or not self.breakpointStatus.hardPassed or self.scorePercent is None or self.grade is None or self.unavailableReason is not None:
                raise ValueError("An eligible result requires a score/grade and no breakpoint penalty.")
        return self


class RelicScore(ApiModel):
    type: Annotated[int, Field(strict=True, ge=1, le=6)]
    slot: Literal["head", "hands", "body", "feet", "planarSphere", "linkRope"]
    itemId: str
    setId: str
    icon: str | None
    scorePercent: float | None
    grade: str | None
    mainStatCorrect: bool | None

    @model_validator(mode="after")
    def ensure_position_consistency(self) -> Self:
        slots = ("head", "hands", "body", "feet", "planarSphere", "linkRope")
        if slots[self.type - 1] != self.slot:
            raise ValueError("Relic type must identify the same position as slot.")
        return self


class DamageStep(ApiModel):
    actionIndex: int
    actionId: str
    actionType: str
    outputCategory: Literal["damage", "healing", "shield", "buff"]
    value: float
    sharePercent: float | None


class MainCharacterConfiguration(ApiModel):
    eidolon: Annotated[int, Field(ge=0, le=6)]
    lightConeId: str | None
    superimposition: Annotated[int, Field(ge=1, le=5)] | None


class MainCharacterChanges(ApiModel):
    """Source/effective comparison plus the engine's supported affinity selection."""
    applied: bool
    original: MainCharacterConfiguration
    effective: MainCharacterConfiguration
    changedFields: list[Literal["eidolon", "lightConeId", "superimposition"]]
    affinitiveEidolonIds: list[str]
    supportedAffinitiveEidolonIds: list[str]

    @model_validator(mode="after")
    def ensure_changes_match_configurations(self) -> Self:
        actual = [field for field in ("eidolon", "lightConeId", "superimposition")
                  if getattr(self.original, field) != getattr(self.effective, field)]
        if self.changedFields != actual:
            raise ValueError("changedFields must list the actual original/effective differences in field order.")
        if not self.applied and actual:
            raise ValueError("Unapplied overrides cannot alter the effective main character.")
        if not set(self.supportedAffinitiveEidolonIds) <= set(self.affinitiveEidolonIds):
            raise ValueError("Supported affinity IDs must be a subset of reported unlocked IDs.")
        return self


class MainCharacterUsed(MainCharacterConfiguration):
    characterId: str
    icon: str
    lightConeIcon: str | None


class BenchmarkResponse(ApiModel):
    schemaVersion: Literal[1] = 1
    requestId: str
    engineRevision: str
    dataVersion: str
    assumptionsVersion: str
    inputHash: str
    configurationHash: str
    valuePrecision: Literal["exact_affix", "display", "mixed"] | None = None
    sourceProvider: Literal["enka", "hoyolab"]
    characterId: str
    mainCharacterUsed: MainCharacterUsed
    mainCharacterChanges: MainCharacterChanges
    teamMode: Literal["default", "configured"]
    normalizationPolicy: Literal["fribbels_max"]
    assumptions: list[str]
    warnings: list[Issue]
    benchmark: BenchmarkValues
    teamUsed: list[EffectiveTeammate]
    primaryActionId: str | None
    primaryEntityId: str | None
    combatStats: dict[str, StatValue]
    deltaStats: dict[str, DeltaStatValue]
    primaryActionStats: dict[str, StatValue] = Field(default_factory=dict, description="Native primary action/entity stats kept separate from the main character's combat stats.")
    relicScores: list[RelicScore]
    comboDamage: float | None
    damageDistribution: list[DamageStep]

    @model_validator(mode="after")
    def ensure_stat_identity_and_delta_subset(self) -> Self:
        for stats in (self.combatStats, self.deltaStats, self.primaryActionStats):
            if any(key != stat.type for key, stat in stats.items()):
                raise ValueError("Stat dictionary keys must match each stat's type.")
        if not self.deltaStats.keys() <= self.combatStats.keys():
            raise ValueError("deltaStats must be a subset of combatStats.")
        for key, delta in self.deltaStats.items():
            if delta.model_dump(exclude={"delta_value"}) != self.combatStats[key].model_dump():
                raise ValueError("deltaStats rows must preserve the corresponding complete combat stat.")
        return self
