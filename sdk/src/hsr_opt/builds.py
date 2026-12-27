"""Adapt normalized hoyo-py builds to the optimizer's request contract."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, TypeAlias

from hoyo import Language
from hoyo.core.models import ResponseMeta
from hoyo.games.hsr.models.character import Character, Relic

from .errors import NotEligibleError
from .models import (
    BenchmarkRequest,
    ConfiguredTeammate,
    CustomMain,
    FetchCharacterEnvelope,
    ScoringMode,
)
from .models.benchmark.eligibility import relic_slots_issue


class CharacterSnapshot(Protocol):
    """The common part of both fetch_character() responses."""

    @property
    def meta(self) -> ResponseMeta: ...

    @property
    def character(self) -> Character: ...


CharacterInput: TypeAlias = Character | CharacterSnapshot


def _character_parts(character: CharacterInput) -> tuple[Character, ResponseMeta]:
    if isinstance(character, Character):
        return character, ResponseMeta.model_validate(
            {"provider": character.provider, "language": Language.ENGLISH}
        )
    build = getattr(character, "character", None)
    meta = getattr(character, "meta", None)
    if not isinstance(build, Character) or not isinstance(meta, ResponseMeta):
        raise TypeError("Expected a hoyo-py Character or the result of await fetch_character().")
    return build, meta


def _kit_id(character: CharacterInput | str | int) -> str:
    """Mirror the worker's bN kit IDs for the default-team lookup."""
    if isinstance(character, (str, int)):
        return str(character)
    build, _ = _character_parts(character)
    if build.enhancement_id:
        return f"{build.id}b{build.enhancement_id}"
    if build.enhanced:
        raise ValueError("Pass an exact catalog ID for an enhanced character without a variant ID.")
    return str(build.id)


def build_request(
    character: CharacterInput,
    *,
    team: Sequence[ConfiguredTeammate] | None = None,
    relics: Sequence[Relic] | None = None,
    custom_main: CustomMain | None = None,
    scoring_mode: ScoringMode = "auto",
    engine_character_id: str | int | None = None,
) -> BenchmarkRequest:
    """Build an independently editable copy of a character and its options.

    A bare Character carries its provider, but no response language or schema
    version. Use the normalized English/schema-1 defaults in that case.
    """
    build, meta = _character_parts(character)

    if relics is not None:
        pieces = list(relics)
        if not all(isinstance(piece, Relic) for piece in pieces):
            raise TypeError("relics must contain hoyo-py Relic objects.")
        issue = relic_slots_issue(pieces, "mainCharacter.character.relics")
        if issue is not None:
            issue.message = "Supply one relic for each of the six slots."
            raise NotEligibleError(issue)
        # Only the six pieces drive Fribbels. Do not carry stale set summaries
        # or out-of-combat totals from the original equipment.
        build = build.model_copy(
            update={
                "relics": pieces,
                "equipped_relic_sets": [],
                "equipped_planar_sets": [],
                "stats": {},
            }
        )

    # Pydantic normally keeps references to input models, including nested
    # relic stats. Editing a prepared comparison must leave the source intact.
    return BenchmarkRequest(
        mainCharacter=FetchCharacterEnvelope(meta=meta, uid="redacted", player={}, character=build),
        team=list(team) if team is not None else None,
        customMain=custom_main,
        scoringMode=scoring_mode,
        engineCharacterId=str(engine_character_id) if engine_character_id is not None else None,
    ).model_copy(deep=True)


def benchmark_payload(request: BenchmarkRequest) -> dict[str, Any]:
    """Keep explicit null choices, omitting only absent top-level options."""
    omit = {"mainCharacter"}
    for key in ("team", "customMain", "engineCharacterId"):
        if getattr(request, key) is None:
            omit.add(key)
    body = request.model_dump(mode="json", exclude=omit)
    source = request.mainCharacter
    # Rebuild the envelope even for caller-supplied BenchmarkRequest objects.
    # Player/profile fields and provider-specific envelope extras stay local.
    body["mainCharacter"] = {
        "uid": "redacted",
        "player": {},
        "meta": source.meta.model_dump(
            mode="json", include={"provider", "language", "schema_version"}
        ),
        "character": source.character.model_dump(mode="json", round_trip=True),
    }
    return body
