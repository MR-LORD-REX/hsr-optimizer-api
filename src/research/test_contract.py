"""Contract and numerical-policy checks against the production API models."""
from __future__ import annotations

import sys
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, r"C:\VS-code\hoyo-py\src")
from models import BenchmarkValues, BreakpointStatus, MainCharacterChanges
from api.validation import (
    ContractError, SetSelectionSpec, TeammateSetOptionSpec,
    project_benchmark_score, resolve_engine_character_id, resolve_teammate_set, validate_query, validate_request,
)


def envelope():
    return {
        "meta": {"provider": "hoyolab", "language": "en", "schema_version": 1},
        "uid": "synthetic", "player": {},
        "character": {
            "id": 1506, "level": 80, "ascension": 6, "traces": [],
            "light_cone": None, "eidolons_unlocked": 0,
            "relics": [{
                "id": 61000 + i, "level": 15, "type": i, "rarity": 5,
                "stats": [{"type": "HPDelta", "value": 10}],
            } for i in range(1, 7)],
        },
    }


def body():
    return {"mainCharacter": envelope()}


def configured_team():
    return [{"characterId": identifier, "lightCone": "23001", "relicSetId": None, "ornamentSetId": None} for identifier in [1205, "1308", "1414"]]


def set_catalog():
    report = json.loads((Path(__file__).resolve().parents[1] / "http" / "res" / "availableSets.json").read_text(encoding="utf-8"))["body"]
    return {entry["id"]: SetSelectionSpec(
        category=entry["category"],
        options=tuple(TeammateSetOptionSpec(option["selectorId"], option["state"]) for option in entry["teammateOptions"]),
    ) for entry in report["sets"]}


def expect_error(code, payload, **options):
    with pytest.raises(ContractError) as captured:
        validate_request(payload, **options)
    assert captured.value.code == code


def test_default_mode_accepts_whole_fetch_envelope_and_retains_extras():
    payload = body()
    payload["mainCharacter"]["ttl"] = 60
    parsed = validate_request(payload)
    assert parsed.mainCharacter.model_extra["ttl"] == 60


def test_configured_team_accepts_existing_shape_and_preserves_string_variants():
    payload = body()
    payload["team"] = configured_team()
    payload["team"][0]["characterId"] = "1205b1"
    result = validate_request(payload, team=True, catalog_ids={"1506", "1205b1", "1308", "1414"})
    assert result.team[0].characterId == "1205b1"


@pytest.mark.parametrize("query_team", [False, True])
def test_both_team_modes_have_defined_behavior(query_team):
    payload = body()
    if query_team:
        payload["team"] = configured_team()
    validate_request(payload, team=query_team)


def test_flag_body_mismatches_rejected():
    expect_error("MISSING_TEAM", body(), team=True)
    payload = body()
    payload["team"] = configured_team()
    expect_error("UNEXPECTED_TEAM", payload)


def test_custom_main_requires_explicit_query_and_override_object():
    expect_error("MISSING_CUSTOM_MAIN", body(), custom_main=True)
    payload = body()
    payload["customMain"] = {"eidolon": 2, "lightcone": "23001", "superimposition": 3}
    expect_error("UNEXPECTED_CUSTOM_MAIN", payload)
    parsed = validate_request(payload, custom_main=True)
    assert parsed.customMain.eidolon == 2
    assert parsed.mainCharacter.character.eidolons_unlocked == 0
    assert payload["mainCharacter"]["character"]["eidolons_unlocked"] == 0


@pytest.mark.parametrize("override", [
    {"eidolon": 7, "lightcone": "23001", "superimposition": 1},
    {"eidolon": True, "lightcone": "23001", "superimposition": 1},
    {"eidolon": 0, "lightcone": "23001", "superimposition": 6},
    {"eidolon": 0, "lightcone": "23001"},
    {"eidolon": 0, "lightcone": None, "superimposition": 2},
])
def test_invalid_custom_main_overrides_rejected(override):
    payload = body()
    payload["customMain"] = override
    with pytest.raises(ValidationError):
        validate_request(payload, custom_main=True)


def test_custom_main_lightcone_is_metadata_validated():
    payload = body()
    payload["customMain"] = {"eidolon": 0, "lightcone": "23001", "superimposition": 1}
    expect_error("UNKNOWN_LIGHT_CONE", payload, custom_main=True, light_cone_paths={})
    expect_error("LIGHT_CONE_PATH_MISMATCH", payload, custom_main=True,
                 catalog_ids={"1506"}, character_paths={"1506": "Destruction"},
                 light_cone_paths={"23001": "Preservation"})


def test_teammate_stats_are_not_a_public_model_field():
    payload = body()
    payload["team"] = configured_team()
    payload["team"][0]["stats"] = {"ATK": 4000}
    with pytest.raises(ValidationError):
        validate_request(payload, team=True)


@pytest.mark.parametrize("field,count", [("traces", 257), ("skillTreeList", 257),
    ("relics", 7), ("affinitive_eidolons", 33), ("exRankList", 33)])
def test_oversized_collections_fail_before_nested_validation(field, count):
    payload = body()
    payload["mainCharacter"]["character"][field] = [{}] * count
    with pytest.raises(ValidationError) as failure:
        validate_request(payload)
    assert len(failure.value.errors()) == 1


def test_oversized_relic_stats_fail_before_nested_validation():
    payload = body()
    payload["mainCharacter"]["character"]["relics"][0]["stats"] = [{}] * 6
    with pytest.raises(ValidationError) as failure:
        validate_request(payload)
    assert len(failure.value.errors()) == 1


def test_main_change_metadata_requires_real_differences_and_supported_affinity():
    unchanged = {"eidolon": 0, "lightConeId": "23001", "superimposition": 1}
    value = {"applied": True, "original": unchanged,
             "effective": {**unchanged, "eidolon": 2, "superimposition": 3},
             "changedFields": ["eidolon", "superimposition"],
             "affinitiveEidolonIds": ["130801"], "supportedAffinitiveEidolonIds": ["130801"]}
    MainCharacterChanges.model_validate(value)
    with pytest.raises(ValidationError):
        MainCharacterChanges.model_validate({**value, "changedFields": []})
    with pytest.raises(ValidationError):
        MainCharacterChanges.model_validate({**value, "applied": False})
    with pytest.raises(ValidationError):
        MainCharacterChanges.model_validate({**value, "supportedAffinitiveEidolonIds": ["130802"]})


def test_invalid_eidolon_not_coerced_or_silently_defaulted():
    payload = body()
    payload["team"] = configured_team()
    payload["team"][0]["characterEidolon"] = 7
    with pytest.raises(ValidationError):
        validate_request(payload, team=True)
    payload["team"][0]["characterEidolon"] = True
    with pytest.raises(ValidationError):
        validate_request(payload, team=True)


def test_duplicate_relic_slot_rejected():
    payload = body()
    payload["mainCharacter"]["character"]["relics"][-1]["type"] = 1
    expect_error("INCOMPLETE_OR_DUPLICATE_RELIC_SLOTS", payload)


@pytest.mark.parametrize("rarity,level", [(5, 12), (4, 15)])
def test_relics_requiring_unimplemented_normalization_are_rejected(rarity, level):
    payload = body()
    payload["mainCharacter"]["character"]["relics"][0].update(rarity=rarity, level=level)
    expect_error("UNSUPPORTED_RELIC_NORMALIZATION", payload)


def test_nonfinite_stat_rejected():
    payload = body()
    payload["mainCharacter"]["character"]["relics"][0]["stats"][0]["value"] = float("nan")
    expect_error("NON_FINITE_STAT", payload)


def test_kit_id_mapping_preserves_numeric_provider_id():
    payload = body()
    payload["mainCharacter"]["character"].update(id=1205, enhanced=True, enhancement_id=1)
    request = validate_request(payload, catalog_ids={"1205b1"})
    assert resolve_engine_character_id(request.mainCharacter.character, {"1205b1"}) == "1205b1"
    assert request.mainCharacter.character.id == 1205


def test_unknown_or_ambiguous_variant_rejected():
    payload = body()
    payload["mainCharacter"]["character"].update(enhanced=True)
    expect_error("AMBIGUOUS_KIT_VARIANT", payload, catalog_ids={"1506", "1506b1"})
    payload["mainCharacter"]["character"]["enhancement_id"] = 99
    expect_error("UNKNOWN_CHARACTER", payload, catalog_ids={"1506", "1506b1"})


def test_retained_raw_enka_variant_survives_sdk_alias_gap():
    payload = body()
    payload["mainCharacter"]["character"].update(id=1205, enhanced=False, enhancement_id=None, enhancedId=1)
    parsed = validate_request(payload, catalog_ids={"1205", "1205b1"})
    assert resolve_engine_character_id(parsed.mainCharacter.character, {"1205", "1205b1"}) == "1205b1"


def test_conflicting_variant_fields_rejected():
    payload = body()
    payload["mainCharacter"]["character"].update(id=1205, enhancement_id=1, enhancedId=2)
    expect_error("CONFLICTING_KIT_VARIANT", payload, catalog_ids={"1205b1", "1205b2"})


def test_main_and_variant_cannot_both_be_teammates():
    payload = body()
    payload["team"] = configured_team()
    payload["team"][0]["characterId"] = "1506b1"
    expect_error("DUPLICATE_TEAM_MEMBER", payload, team=True, catalog_ids={"1506", "1506b1", "1308", "1414"})


def test_unexpected_api_body_fields_rejected():
    payload = body()
    payload["slot"] = 1
    with pytest.raises(ValidationError):
        validate_request(payload)


def test_unknown_fetch_schema_requires_an_explicit_adapter():
    payload = body()
    payload["mainCharacter"]["meta"]["schema_version"] = 2
    expect_error("UNSUPPORTED_FETCH_SCHEMA", payload)


@pytest.mark.parametrize("provider", ["hoyolab", "enka"])
def test_actual_sanitized_fetch_models_fit_the_proposed_contract(provider):
    here = Path(__file__).resolve().parent
    fixture = here.parent / "runs" / "showcase-pairs.sanitized.json"
    if not fixture.exists():
        pytest.fail("Current sanitized provider capture is required for contract validation")
    captured = json.loads(fixture.read_text(encoding="utf-8"))
    catalog = json.loads((here.parents[1] / "hsr-optimizer/src/data/game_data.json").read_text(encoding="utf-8"))
    for pair in captured["pairs"]:
        if pair[provider] is None:
            continue
        character = pair[provider]["model"]
        payload = {"mainCharacter": {
            "meta": {"provider": provider, "language": "en", "schema_version": 1},
            "uid": "synthetic", "player": {}, "character": character,
        }}
        parsed = validate_request(payload, catalog_ids=set(catalog["characters"]))
        resolved = resolve_engine_character_id(parsed.mainCharacter.character, set(catalog["characters"]))
        if provider == "enka" and character.get("enhancedId"):
            assert resolved.endswith(f"b{character['enhancedId']}")


def test_set_selections_are_explicit_even_when_no_effect_is_selected():
    payload = body()
    payload["team"] = configured_team()
    del payload["team"][0]["relicSetId"]
    with pytest.raises(ValidationError):
        validate_request(payload, team=True)


def test_supported_set_ids_resolve_to_engine_effects_with_explicit_stack_state():
    catalog = set_catalog()
    assert resolve_teammate_set("121", state="oneStack", category="relic", catalog=catalog, path="set") == "Sacerdos' Relived Ordeal 1x"
    assert resolve_teammate_set("121", state="twoStacks", category="relic", catalog=catalog, path="set") == "Sacerdos' Relived Ordeal 2x"
    assert resolve_teammate_set("310", state=None, category="ornament", catalog=catalog, path="set") == "Broken Keel"


@pytest.mark.parametrize("set_id,state,category,code", [
    ("121", None, "relic", "SET_STATE_REQUIRED"),
    ("114", "oneStack", "relic", "UNSUPPORTED_SET_STATE"),
    ("310", None, "relic", "SET_CATEGORY_MISMATCH"),
    ("101", None, "relic", "UNSUPPORTED_TEAMMATE_SET"),
    ("unknown", None, "ornament", "UNKNOWN_SET"),
    (None, "oneStack", "relic", "SET_STATE_WITHOUT_SET"),
])
def test_invalid_or_unsupported_set_selection_rejected(set_id, state, category, code):
    with pytest.raises(ContractError) as captured:
        resolve_teammate_set(set_id, state=state, category=category, catalog=set_catalog(), path="set")
    assert captured.value.code == code


def test_team_set_membership_validation_is_applied_to_request():
    payload = body()
    payload["team"] = configured_team()
    payload["team"][0].update(relicSetId="121", relicSetState="twoStacks", ornamentSetId="310")
    validate_request(payload, team=True, set_catalog=set_catalog())
    payload["team"][0]["relicSetId"] = "101"
    expect_error("UNSUPPORTED_TEAMMATE_SET", payload, team=True, set_catalog=set_catalog())


def test_unknown_light_cone_or_path_mismatch_rejected():
    payload = body()
    payload["team"] = configured_team()
    expect_error("UNKNOWN_LIGHT_CONE", payload, team=True, light_cone_paths={})
    expect_error("LIGHT_CONE_PATH_MISMATCH", payload, team=True,
                 light_cone_paths={"23001": "Preservation"},
                 character_paths={"1205": "Destruction", "1308": "Preservation", "1414": "Preservation"})


def test_unknown_query_parameters_are_not_silently_ignored():
    validate_query({"team": "false"}, {"team"})
    with pytest.raises(ContractError) as captured:
        validate_query({"unsupportedFlag": "true"}, {"team"})
    assert captured.value.code == "UNKNOWN_QUERY_PARAMETER"


def test_routes_and_query_defaults_match_the_revised_contract():
    from export_contract import app
    schema = app.openapi()
    assert set(schema["paths"]) == {
        "/api/benchmark", "/api/getDefaultTeam", "/api/availableCharacters",
        "/api/availableLightcones", "/api/availablePaths", "/api/availableElements",
        "/api/availableSets", "/api/availableStats", "/api/capabilities",
        "/health/live", "/health/ready",
    }
    params = schema["paths"]["/api/benchmark"]["post"]["parameters"]
    assert [(param["name"], param["schema"].get("default")) for param in params] == [("team", False), ("customMain", False)]
    teammate_schema = schema["components"]["schemas"]["ConfiguredTeammate"]
    assert {"relicSetId", "ornamentSetId"} <= set(teammate_schema["required"])
    assert schema["components"]["schemas"]["BenchmarkResponse"]["properties"]["teamMode"]["enum"] == ["default", "configured"]


def test_http_query_guard_rejects_unsupported_flag_before_calculation():
    from fastapi.testclient import TestClient
    from export_contract import app
    # Query validation occurs before simulation and needs no worker lifespan.
    client = TestClient(app)
    response = client.post("/api/benchmark?unsupportedFlag=true", json=body())
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "UNKNOWN_QUERY_PARAMETER"


def test_hard_breakpoint_failure_keeps_negative_diagnostic_out_of_public_score():
    status = BreakpointStatus(hardPassed=False, failures=[{
        "statId": "SPD", "severity": "hard", "threshold": 180,
        "actualValue": 179, "unit": "flat", "penaltyEffect": "zeroOutput",
    }])
    score = project_benchmark_score(actual_value=0, baseline_value=100, benchmark_value=200,
                                    perfection_value=300, grade="F", breakpoint_status=status)
    assert score["scorePercent"] == 0
    assert score["grade"] == "F"
    assert score["eligibility"] == "failedBreakpoint"
    assert score["rawScorePercent"] == pytest.approx(-100)
    assert score["unavailableReason"] == "hard-breakpoint"
    values = {
        "mode": "dps", "metric": "Combo DMG", "unit": "damage", "actualValue": 0,
        "rawOutputValue": 100, "baselineValue": 100, "benchmarkValue": 200, "perfectionValue": 300,
        "breakpointStatus": status, "effectiveSpeedTarget": 180, **score,
    }
    parsed = BenchmarkValues.model_validate(values)
    assert parsed.rawOutputValue > parsed.actualValue
    values["scorePercent"] = score["rawScorePercent"]
    with pytest.raises(ValidationError):
        BenchmarkValues.model_validate(values)


def test_scaled_hard_breakpoint_preserves_kafka_engine_score_and_grade():
    status = BreakpointStatus(hardPassed=False, failures=[{
        "statId": "EHR", "severity": "hard", "threshold": 0.7,
        "actualValue": 0.69, "unit": "ratio", "penaltyEffect": "scaled",
    }])
    score = project_benchmark_score(actual_value=150, baseline_value=100, benchmark_value=200,
                                    perfection_value=300, grade="B", breakpoint_status=status)
    assert score["scorePercent"] == pytest.approx(50)
    assert score["grade"] == "B"
    assert score["eligibility"] == "penalized"
    BenchmarkValues.model_validate({
        "mode": "dps", "metric": "Combo DMG", "unit": "damage", "actualValue": 150,
        "rawOutputValue": 160, "baselineValue": 100, "benchmarkValue": 200, "perfectionValue": 300,
        "breakpointStatus": status, "effectiveSpeedTarget": 160, **score,
    })


def test_undefined_normalization_exposes_null_score_with_reason():
    status = BreakpointStatus(hardPassed=True, failures=[])
    score = project_benchmark_score(actual_value=100, baseline_value=100, benchmark_value=100,
                                    perfection_value=100, grade="F", breakpoint_status=status)
    assert score["scorePercent"] is None
    assert score["grade"] is None
    assert score["eligibility"] == "notScoreable"
    BenchmarkValues.model_validate({
        "mode": "dps", "metric": "Combo DMG", "unit": "damage", "actualValue": 100,
        "baselineValue": 100, "benchmarkValue": 100, "perfectionValue": 100,
        "breakpointStatus": status, "effectiveSpeedTarget": None, **score,
    })


def test_actual_http_examples_match_request_and_response_models():
    import models

    http = Path(__file__).resolve().parents[1] / "http"
    requests = {path.stem: path for path in (http / "req").glob("*.json")}
    responses = {path.stem: path for path in (http / "res").glob("*.json")}
    assert requests and set(requests) == set(responses)
    response_models = {
        "availableCharacters": models.CharacterCatalogResponse,
        "availableLightcones": models.LightConeCatalogResponse,
        "availablePaths": models.PathsResponse,
        "availableElements": models.ElementsResponse,
        "availableSets": models.SetsResponse,
        "availableStats": models.StatsResponse,
        "getDefaultTeam": models.DefaultTeamResponse,
        "capabilities": models.CapabilitiesResponse,
        "health": models.HealthResponse,
        "benchmark": models.BenchmarkResponse,
        "error": models.ErrorResponse,
    }
    for name, path in responses.items():
        result = json.loads(path.read_text(encoding="utf-8"))
        response_models[name.split("_", 1)[0]].model_validate(result["body"])
        if name.startswith("benchmark_") and result["status"] == 200:
            request = json.loads(requests[name].read_text(encoding="utf-8"))
            flags = request.get("query", {})
            validate_request(request["body"], team=flags.get("team") == "true",
                             custom_main=flags.get("customMain") == "true")


def battle_stat(kind="MaxHP", **overrides):
    return {"type": kind, "base_value": 2000, "added_value": 1000, "value": 3000,
            "name": "HP", "icon": "https://assets.example/IconMaxHP.webp",
            "is_percentage": False, "formatted_value": "3000", **overrides}


def test_battle_stat_has_hoyo_property_fields_and_one_icon():
    from models import StatValue

    stat = StatValue.model_validate(battle_stat())
    assert stat.base_value + stat.added_value == stat.value
    assert set(stat.model_dump()) == {"type", "base_value", "added_value", "value", "name", "icon", "is_percentage", "formatted_value"}
    with pytest.raises(ValidationError):
        StatValue.model_validate(battle_stat(icon_sources={"enka": "https://assets.example/IconMaxHP.webp"}))
    with pytest.raises(ValidationError):
        StatValue.model_validate(battle_stat(added_value=900))
    # Entity-specific statistics can be available without a trustworthy base decomposition.
    StatValue.model_validate(battle_stat(base_value=None, added_value=None))


def test_delta_stat_preserves_battle_total_and_signed_change():
    from models import DeltaStatValue

    stat = DeltaStatValue.model_validate(battle_stat(delta_value=-250))
    assert stat.value == 3000
    assert stat.delta_value == -250
    with pytest.raises(ValidationError):
        DeltaStatValue.model_validate(battle_stat(delta_value=0))


@pytest.mark.parametrize("position,slot", list(enumerate(("head", "hands", "body", "feet", "planarSphere", "linkRope"), start=1)))
def test_relic_score_numeric_type_agrees_with_hoyo_position(position, slot):
    from models import RelicScore

    payload = {"type": position, "slot": slot, "itemId": "61311", "setId": "131", "icon": None,
               "scorePercent": 50, "grade": "A", "mainStatCorrect": True}
    assert RelicScore.model_validate(payload).type == position
    payload["type"] = position % 6 + 1
    with pytest.raises(ValidationError):
        RelicScore.model_validate(payload)


def test_teammate_selected_sets_are_explicit_nullable_and_match_effects():
    from models import EffectiveTeammate

    base = {"characterId": "1502", "icon": "https://assets.example/1502.webp", "eidolon": 0,
            "lightConeId": None, "lightConeIcon": None, "superimposition": None,
            "setEffects": [], "selectedRelicsSet": None, "selectedPlanarSet": None}
    assert EffectiveTeammate.model_validate(base).selectedPlanarSet is None
    selected = {"id": "310", "name": "Broken Keel", "icon": "https://assets.example/310.webp", "pieces": 2,
                "selectorId": "Broken Keel", "state": None, "source": "configured"}
    effect = {"setId": "310", "icon": selected["icon"], "pieces": 2, "selectorId": "Broken Keel", "state": None, "source": "configured"}
    base.update(selectedPlanarSet=selected, setEffects=[effect])
    assert EffectiveTeammate.model_validate(base).selectedPlanarSet.id == "310"
    base["selectedPlanarSet"] = None
    with pytest.raises(ValidationError):
        EffectiveTeammate.model_validate(base)
    base.update(selectedRelicsSet=selected)
    with pytest.raises(ValidationError):
        EffectiveTeammate.model_validate(base)


def changed_response_fixture():
    from models import BenchmarkResponse

    response = json.loads((Path(__file__).resolve().parents[1] / "http/res/benchmark_default_enka.json").read_text(encoding="utf-8"))["body"]
    response["combatStats"] = {"MaxHP": battle_stat()}
    response["deltaStats"] = {"MaxHP": battle_stat(delta_value=500)}
    response["primaryActionStats"] = {}
    for index, relic in enumerate(response["relicScores"], start=1):
        relic["type"] = index
    for member in response["teamUsed"]:
        # This fixture's default team has no selected teammate set effects.
        assert not member["setEffects"]
        member["selectedRelicsSet"] = None
        member["selectedPlanarSet"] = None
    BenchmarkResponse.model_validate(response)
    return response


def test_response_delta_stats_require_matching_property_identity_and_battle_values():
    from models import BenchmarkResponse

    response = changed_response_fixture()
    response["deltaStats"]["Attack"] = response["deltaStats"].pop("MaxHP")
    with pytest.raises(ValidationError):
        BenchmarkResponse.model_validate(response)
    response = changed_response_fixture()
    response["deltaStats"]["MaxHP"].update(base_value=1900, added_value=1000, value=2900)
    with pytest.raises(ValidationError):
        BenchmarkResponse.model_validate(response)
    response = changed_response_fixture()
    response["deltaStats"]["Attack"] = battle_stat("Attack", delta_value=300)
    with pytest.raises(ValidationError):
        BenchmarkResponse.model_validate(response)
