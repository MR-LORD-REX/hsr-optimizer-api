"""Capture real HTTP request/response examples through FastAPI and the Node worker.

Run from the repository root with the current hoyo-py installed:
    py -3.12 -B src/research/generate_http_examples.py
No provider credentials are needed; use the independently captured snapshots.
"""
from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path
from time import perf_counter

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
from fastapi.testclient import TestClient
from api.main import create_app
from api.settings import Settings


def write(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def main():
    capture = json.loads((SRC / "runs" / "showcase-pairs.sanitized.json").read_text(encoding="utf-8"))
    pair = next(row for row in capture["pairs"] if row["engineId"] == "1506")
    requests, responses, summary = SRC / "http" / "req", SRC / "http" / "res", []
    with TestClient(create_app(Settings(deadline_seconds=120))) as client:
        def record(name, method, path, *, query=None, body=None, expected=200):
            descriptor = {"method": method, "path": path, "query": query or {}}
            if body is not None:
                descriptor["body"] = body
            start = perf_counter()
            response = client.request(method, path, params=query, json=body) if body is not None else client.request(method, path, params=query)
            data = response.json()
            write(requests / (name + ".json"), descriptor)
            write(responses / (name + ".json"), {"status": response.status_code, "body": data})
            summary.append({"name": name, "status": response.status_code, "elapsedSeconds": round(perf_counter() - start, 3)})
            if response.status_code != expected:
                raise AssertionError(f"{name}: expected {expected}, got {response.status_code}: {json.dumps(data)[:1500]}")
            return data

        defaults = record("getDefaultTeam", "GET", "/api/getDefaultTeam", query={"charId": "1506"})
        record("getDefaultTeam_archer", "GET", "/api/getDefaultTeam", query={"charId": "1015"})
        cones = record("availableLightcones", "GET", "/api/availableLightcones", query={"includeBeta": "true"})
        record("availableCharacters", "GET", "/api/availableCharacters", query={"includeBeta": "true"})
        record("availableCharacters_released", "GET", "/api/availableCharacters", query={"includeBeta": "false"})
        record("availableLightcones_released", "GET", "/api/availableLightcones", query={"includeBeta": "false"})
        record("availablePaths", "GET", "/api/availablePaths")
        record("availableElements", "GET", "/api/availableElements")
        sets = record("availableSets", "GET", "/api/availableSets", query={"category": "all"})
        record("availableStats", "GET", "/api/availableStats")
        record("capabilities", "GET", "/api/capabilities")
        record("health_live", "GET", "/health/live")
        record("health_ready", "GET", "/health/ready")

        bodies = {}
        for provider in ("enka", "hoyolab"):
            bodies[provider] = {"schemaVersion": 1, "mainCharacter": {
                "meta": {"provider": provider, "language": "en", "schema_version": 1, "fetched_at": capture["capturedOn"]},
                "uid": "redacted", "player": {}, "character": pair[provider]["model"]}, "scoringMode": "auto"}
            record("benchmark_default_" + provider, "POST", "/api/benchmark", query={"team": "false", "customMain": "false"}, body=bodies[provider])

        configured = deepcopy(bodies["enka"])
        configured["team"] = defaults["configuredTeam"]
        assert len(configured["team"]) == 3
        keel = next(row for row in sets["sets"] if row["id"] == "310")
        assert keel["teammateSelectable"]
        configured["team"][0]["ornamentSetId"] = "310"
        sacerdos = next(row for row in sets["sets"] if row["id"] == "121")
        assert sacerdos["teammateSelectable"]
        assert any(option["state"] == "twoStacks" for option in sacerdos["teammateOptions"])
        configured["team"][0]["relicSetId"] = "121"
        configured["team"][0]["relicSetState"] = "twoStacks"
        record("benchmark_configured_team", "POST", "/api/benchmark", query={"team": "true"}, body=configured)

        current_cone = str(pair["enka"]["model"]["light_cone"]["id"])
        matching_path = next(row["path"]["id"] for row in cones["lightCones"] if row["id"] == current_cone)
        alternate = next(row["id"] for row in cones["lightCones"] if row["id"] != current_cone and row["path"]["id"] == matching_path and not row["unreleased"])
        overridden = deepcopy(bodies["enka"])
        overridden["customMain"] = {"eidolon": 2, "lightcone": alternate, "superimposition": 5}
        result = record("benchmark_custom_main", "POST", "/api/benchmark", query={"customMain": "true"}, body=overridden)
        assert result["mainCharacterChanges"]["applied"]
        assert "lightConeId" in result["mainCharacterChanges"]["changedFields"]
        assert result["mainCharacterUsed"]["lightConeId"] == alternate
        combined = deepcopy(configured)
        combined["customMain"] = overridden["customMain"]
        record("benchmark_custom_main_and_team", "POST", "/api/benchmark", query={"team": "true", "customMain": "true"}, body=combined)
        unequipped = deepcopy(bodies["enka"])
        unequipped["customMain"] = {"eidolon": 0, "lightcone": None, "superimposition": 1}
        record("benchmark_unequipped_main", "POST", "/api/benchmark", query={"customMain": "true"}, body=unequipped)
        affinity_pair = next(row for row in capture["pairs"] if row["engineId"] == "1308")
        affinity_character = affinity_pair["enka"]["model"]
        affinity_body = deepcopy(bodies["enka"])
        affinity_body["mainCharacter"]["character"] = affinity_character
        affinity_outputs = []
        for eidolon in (3, 5):
            selected = deepcopy(affinity_body)
            selected["customMain"] = {"eidolon": eidolon, "lightcone": str(affinity_character["light_cone"]["id"]),
                "superimposition": affinity_character["light_cone"]["superimpose"]}
            result = record("benchmark_affinity_custom_e" + str(eidolon), "POST", "/api/benchmark", query={"customMain": "true"}, body=selected)
            assert result["mainCharacterChanges"]["supportedAffinitiveEidolonIds"]
            assert result["mainCharacterUsed"]["eidolon"] == eidolon
            affinity_outputs.append(result)
        assert affinity_outputs[0]["comboDamage"] != affinity_outputs[1]["comboDamage"]
        assert affinity_outputs[0]["mainCharacterChanges"]["supportedAffinitiveEidolonIds"] == affinity_outputs[1]["mainCharacterChanges"]["supportedAffinitiveEidolonIds"]
        record("error_missing_custom_main", "POST", "/api/benchmark", query={"customMain": "true"}, body=bodies["enka"], expected=422)
        record("error_missing_team", "POST", "/api/benchmark", query={"team": "true"}, body=bodies["enka"], expected=422)
        record("error_unsupported_query", "POST", "/api/benchmark", query={"customTeamStats": "true"}, body=bodies["enka"], expected=422)
        record("error_unknown_character", "GET", "/api/getDefaultTeam", query={"charId": "1015b"}, expected=404)
    write(SRC / "http" / "index.json", {"sourceCapture": "../runs/showcase-pairs.sanitized.json", "accountIdentityRedacted": True,
        "method": "Actual requests through FastAPI, its subprocess pool and the bundled Fribbels worker; no synthetic benchmark responses.", "samples": summary})
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
