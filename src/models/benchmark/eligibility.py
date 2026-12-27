"""Build eligibility checks shared by the Python SDK and API."""

from __future__ import annotations

import math
from collections.abc import Sequence

from hoyo.games.hsr.models.character import Character, Relic

from ..errors import ErrorDetail


def relic_slots_issue(relics: Sequence[Relic], path: str) -> ErrorDetail | None:
    if len(relics) != 6 or {int(relic.type) for relic in relics} != set(range(1, 7)):
        return ErrorDetail(
            code="INCOMPLETE_OR_DUPLICATE_RELIC_SLOTS",
            path=path,
            message="Six unique equipped slots are required.",
        )
    return None


def build_eligibility_issue(
    character: Character, path: str = "mainCharacter.character"
) -> ErrorDetail | None:
    """Return the first build rejection that can be determined without engine data."""
    if not 1 <= character.level <= 80 or not 0 <= character.eidolons_unlocked <= 6:
        return ErrorDetail(
            code="INVALID_CHARACTER_LEVEL_OR_EIDOLON",
            path=path,
            message="Character level or eidolon is outside game bounds.",
        )
    if character.light_cone and not 1 <= character.light_cone.level <= 80:
        return ErrorDetail(
            code="INVALID_LIGHT_CONE_LEVEL",
            path=f"{path}.light_cone",
            message="Light cone level is outside game bounds.",
        )
    issue = relic_slots_issue(character.relics, f"{path}.relics")
    if issue is not None:
        return issue
    for i, relic in enumerate(character.relics):
        relic_path = f"{path}.relics[{i}]"
        if relic.rarity != 5 or relic.level != 15:
            return ErrorDetail(
                code="UNSUPPORTED_RELIC_NORMALIZATION",
                path=relic_path,
                message=(
                    "This benchmark implementation requires six five-star +15 relics; "
                    "unfinished and lower-rarity relics need an explicit normalization adapter."
                ),
            )
        if not 1 <= len(relic.stats) <= 5:
            return ErrorDetail(
                code="INVALID_RELIC_SHAPE",
                path=relic_path,
                message="Relic must have a main stat and at most four active substats.",
            )
        if any(not math.isfinite(stat.value) for stat in relic.stats):
            return ErrorDetail(
                code="NON_FINITE_STAT", path=relic_path, message="Stat values must be finite."
            )
    if any(not math.isfinite(stat.value) for stat in character.stats.values()):
        return ErrorDetail(
            code="NON_FINITE_STAT", path=f"{path}.stats", message="Stat values must be finite."
        )
    return None
