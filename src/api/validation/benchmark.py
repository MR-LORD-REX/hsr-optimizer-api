"""Benchmark request, kit, and configured-set validation."""
from __future__ import annotations

import math
from dataclasses import dataclass
from hoyo.games.hsr.models.character import Character
from models.common import SetCategory
from models.benchmark.request import BenchmarkRequest
from .errors import ContractError


@dataclass(frozen=True)
class TeammateSetOptionSpec:
    """Request-scoped projection of one actual engine teammate option."""
    selector_id: str
    state: str | None = None


@dataclass(frozen=True)
class SetSelectionSpec:
    category: SetCategory
    options: tuple[TeammateSetOptionSpec, ...] = ()


def resolve_teammate_set(
    set_id: str | None,
    *,
    state: str | None,
    category: SetCategory,
    catalog: dict[str, SetSelectionSpec],
    path: str,
) -> str | None:
    """Resolve real item set ID + state to a validated engine EFFECT selector."""
    if set_id is None:
        if state is not None:
            raise ContractError("SET_STATE_WITHOUT_SET", path, "Set state requires a selected set.")
        return None
    spec = catalog.get(set_id)
    if spec is None:
        raise ContractError("UNKNOWN_SET", path, "Set is absent from this engine snapshot.")
    if spec.category != category:
        raise ContractError("SET_CATEGORY_MISMATCH", path, "Set belongs to the other equipment category.")
    if not spec.options:
        raise ContractError("UNSUPPORTED_TEAMMATE_SET", path, "Set has no supported teammate buff selection in this engine.")
    matches = [option for option in spec.options if option.state == state]
    if not matches:
        code = "SET_STATE_REQUIRED" if state is None else "UNSUPPORTED_SET_STATE"
        raise ContractError(code, path, "Select an explicit state advertised by the set catalog.")
    if len(matches) != 1:
        raise ContractError("AMBIGUOUS_SET_SELECTION", path, "Set selection is ambiguous in the engine catalog.")
    return matches[0].selector_id


def base_engine_id(identifier: str) -> str:
    """Current metadata's bN variants share a playable character identity."""
    return identifier.split("b", 1)[0]


def resolve_engine_character_id(
    character: Character,
    catalog_ids: set[str],
    explicit: str | None = None,
) -> str:
    base = str(character.id)
    # Updated hoyo-py accepts both aliases. If a caller supplies both, Pydantic
    # retains the unused spelling as an extra; reject disagreement rather than
    # allowing alias precedence to silently pick a different combat kit.
    extras = character.model_extra or {}
    variants = [value for value in (character.enhancement_id,
                extras.get("enhancedId"), extras.get("enhancement_id")) if value is not None]
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in variants):
        raise ContractError("INVALID_KIT_VARIANT", "mainCharacter.character.enhancement_id", "Enhancement ID must be a nonnegative integer.")
    if len(set(variants)) > 1:
        raise ContractError("CONFLICTING_KIT_VARIANT", "mainCharacter.character", "Modeled and retained enhancement IDs disagree.")
    variant = variants[0] if variants else None
    if explicit is not None:
        candidate = explicit
        if base_engine_id(candidate) != base:
            raise ContractError("CHARACTER_ID_MISMATCH", "engineCharacterId", "Override belongs to another character.")
    elif variant:
        candidate = f"{base}b{variant}"
    elif character.enhanced:
        raise ContractError("AMBIGUOUS_KIT_VARIANT", "mainCharacter.character", "Enhanced kit requires an enhancement ID or exact engine ID.")
    else:
        candidate = base
    if candidate not in catalog_ids:
        raise ContractError("UNKNOWN_CHARACTER", "mainCharacter.character.id", "Character kit is absent from this engine snapshot.")
    return candidate


def validate_build_shape(character: Character, path: str) -> None:
    """Shape guard; source precision, preview safety, and kit fidelity are separate gates."""
    if not 1 <= character.level <= 80 or not 0 <= character.eidolons_unlocked <= 6:
        raise ContractError("INVALID_CHARACTER_LEVEL_OR_EIDOLON", path, "Character level or eidolon is outside game bounds.")
    if character.light_cone and not 1 <= character.light_cone.level <= 80:
        raise ContractError("INVALID_LIGHT_CONE_LEVEL", path + ".light_cone", "Light cone level is outside game bounds.")
    if len(character.relics) != 6 or {int(r.type) for r in character.relics} != set(range(1, 7)):
        raise ContractError("INCOMPLETE_OR_DUPLICATE_RELIC_SLOTS", path + ".relics", "Six unique equipped slots are required.")
    for i, relic in enumerate(character.relics):
        if relic.rarity != 5 or relic.level != 15:
            raise ContractError("UNSUPPORTED_RELIC_NORMALIZATION", f"{path}.relics[{i}]", "This benchmark implementation requires six five-star +15 relics; unfinished and lower-rarity relics need an explicit normalization adapter.")
        if not 0 <= relic.level <= 15 or not 1 <= len(relic.stats) <= 5:
            raise ContractError("INVALID_RELIC_SHAPE", f"{path}.relics[{i}]", "Relic must have a main stat and at most four active substats.")
        for stat in relic.stats:
            if not math.isfinite(stat.value):
                raise ContractError("NON_FINITE_STAT", f"{path}.relics[{i}]", "Stat values must be finite.")
    for stat in character.stats.values():
        if not math.isfinite(stat.value):
            raise ContractError("NON_FINITE_STAT", path + ".stats", "Stat values must be finite.")


def validate_request(
    body: dict,
    *,
    team: bool = False,
    custom_main: bool = False,
    catalog_ids: set[str] | None = None,
    character_paths: dict[str, str] | None = None,
    light_cone_paths: dict[str, str] | None = None,
    set_catalog: dict[str, SetSelectionSpec] | None = None,
) -> BenchmarkRequest:
    """Cross-check query flags and body. Production maps ContractError to safe HTTP 422.

    Do not treat this shape validation as proof that HoYoLAB preview stats are absent.
    """
    request = BenchmarkRequest.model_validate(body)
    if request.mainCharacter.meta.schema_version != 1:
        raise ContractError("UNSUPPORTED_FETCH_SCHEMA", "mainCharacter.meta.schema_version", "Fetch schema version is unsupported by this adapter.")
    if not team and request.team is not None:
        raise ContractError("UNEXPECTED_TEAM", "team", "Omit team when team=false.")
    if team and request.team is None:
        raise ContractError("MISSING_TEAM", "team", "team=true requires exactly three teammates.")
    if not custom_main and request.customMain is not None:
        raise ContractError("UNEXPECTED_CUSTOM_MAIN", "customMain", "Omit customMain when customMain=false.")
    if custom_main and request.customMain is None:
        raise ContractError("MISSING_CUSTOM_MAIN", "customMain", "customMain=true requires eidolon, lightcone, and superimposition overrides.")
    validate_build_shape(request.mainCharacter.character, "mainCharacter.character")
    main_id = None
    if catalog_ids is not None:
        main_id = resolve_engine_character_id(request.mainCharacter.character, catalog_ids, request.engineCharacterId)
        used = {base_engine_id(main_id)}
        for i, member in enumerate(request.team or []):
            member_id = member.characterId
            if member_id not in catalog_ids:
                raise ContractError("UNKNOWN_CHARACTER", f"team[{i}].characterId", "Teammate kit is absent from this engine snapshot.")
            identity = base_engine_id(member_id)
            if identity in used:
                raise ContractError("DUPLICATE_TEAM_MEMBER", f"team[{i}]", "A character cannot occupy two team slots.")
            used.add(identity)
    if request.customMain is not None and request.customMain.lightcone is not None and light_cone_paths is not None:
        light_cone_id = request.customMain.lightcone
        if light_cone_id not in light_cone_paths:
            raise ContractError("UNKNOWN_LIGHT_CONE", "customMain.lightcone", "Light cone is absent from this engine snapshot.")
        main_path = character_paths.get(main_id) if character_paths is not None and main_id is not None else None
        if main_path is not None and main_path != light_cone_paths[light_cone_id]:
            raise ContractError("LIGHT_CONE_PATH_MISMATCH", "customMain.lightcone", "Light cone path does not match the main character path.")
    for i, member in enumerate(request.team or []):
        if light_cone_paths is not None and member.lightCone is not None:
            if member.lightCone not in light_cone_paths:
                raise ContractError("UNKNOWN_LIGHT_CONE", f"team[{i}].lightCone", "Light cone is absent from this engine snapshot.")
            if character_paths is not None and character_paths.get(member.characterId) != light_cone_paths[member.lightCone]:
                raise ContractError("LIGHT_CONE_PATH_MISMATCH", f"team[{i}].lightCone", "Light cone path does not match the teammate path.")
        if member.relicSetId is None and member.relicSetState is not None:
            raise ContractError("SET_STATE_WITHOUT_SET", f"team[{i}].relicSetState", "Set state requires a selected relic set.")
        if set_catalog is not None:
            resolve_teammate_set(member.relicSetId, state=member.relicSetState, category="relic", catalog=set_catalog, path=f"team[{i}].relicSetId")
            resolve_teammate_set(member.ornamentSetId, state=None, category="ornament", catalog=set_catalog, path=f"team[{i}].ornamentSetId")
    return request
