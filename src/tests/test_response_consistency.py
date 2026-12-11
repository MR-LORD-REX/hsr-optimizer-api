"""Check actual API samples against the fetching library's display conventions."""
import json
from pathlib import Path

from hoyo.games.hsr.models.character import Stat

HTTP = Path(__file__).resolve().parents[1] / "http"


def samples():
    return [json.loads(path.read_text(encoding="utf-8"))["body"]
        for path in (HTTP / "res").glob("benchmark_*.json")]


def test_combat_stats_use_actual_hoyo_stat_format_and_identity():
    for response in samples():
        assert "MaxHP" in response["combatStats"]
        assert "HP" not in response["combatStats"]
        assert "sourceEntityCR" not in response["combatStats"]
        for key, row in response["combatStats"].items():
            assert key == row["type"]
            assert "icon_sources" not in row
            modeled = Stat.model_validate(row)
            assert modeled.is_percentage == row["is_percentage"]
            assert modeled.formatted_value == row["formatted_value"]


def test_changed_stats_preserve_full_combat_values():
    for response in samples():
        assert response["deltaStats"].keys() <= response["combatStats"].keys()
        for key, delta in response["deltaStats"].items():
            assert delta["delta_value"] != 0
            assert {field: value for field, value in delta.items() if field != "delta_value"} == response["combatStats"][key]


def test_selected_teammate_set_icons_match_the_actual_request():
    request = json.loads((HTTP / "req/benchmark_configured_team.json").read_text(encoding="utf-8"))["body"]
    response = json.loads((HTTP / "res/benchmark_configured_team.json").read_text(encoding="utf-8"))["body"]
    for source, member in zip(request["team"], response["teamUsed"], strict=True):
        assert member["characterId"] == source["characterId"]
        for request_field, response_field in (("relicSetId", "selectedRelicsSet"), ("ornamentSetId", "selectedPlanarSet")):
            selected = member[response_field]
            if source[request_field] is None:
                assert selected is None
            else:
                assert selected["id"] == source[request_field]
                assert selected["name"] and selected["icon"]
                assert selected["source"] == "configured"


def test_relic_position_can_join_the_original_hoyo_model():
    for path in (HTTP / "res").glob("benchmark_*.json"):
        response = json.loads(path.read_text(encoding="utf-8"))["body"]
        request = json.loads((HTTP / "req" / path.name).read_text(encoding="utf-8"))["body"]
        source_by_type = {row["type"]: row for row in request["mainCharacter"]["character"]["relics"]}
        assert {row["type"] for row in response["relicScores"]} == set(source_by_type)
        for relic in response["relicScores"]:
            assert relic["itemId"] == str(source_by_type[relic["type"]]["id"])
