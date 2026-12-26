"""Synthetic builds and responses. The SDK suite needs no game account or worker."""

import hoyo
import pytest
from hoyo.games.hsr.models.character import Character


@pytest.fixture
def character():
    main_stats = [
        ("HPDelta", 705.6),
        ("AttackDelta", 352.8),
        ("CriticalChanceBase", 0.324),
        ("SpeedDelta", 25.032),
        ("DefenceAddedRatio", 0.54),
        ("AttackAddedRatio", 0.432),
    ]
    return Character.model_validate(
        {
            "id": 1506,
            "level": 80,
            "ascension": 6,
            "traces": [],
            "provider": "enka",
            "relics": [
                {
                    "id": (61290 if slot <= 4 else 63250) + slot,
                    "type": slot,
                    "rarity": 5,
                    "level": 15,
                    "stats": [
                        {"type": key, "value": value},
                        {"type": "CriticalDamage", "value": 0.11664},
                    ],
                }
                for slot, (key, value) in enumerate(main_stats, 1)
            ],
        }
    )


@pytest.fixture
def capabilities():
    return {
        "apiVersion": "1.1.0",
        "supportedHoyoPyVersion": hoyo.__version__,
        "engineRevision": "test-engine",
        "dataVersion": "test-data",
        "assumptionsVersion": "fribbels-max-v1",
        "sourceSchemas": {"enka": [1], "hoyolab": [1]},
        "scoringModes": ["dps", "buffer", "heal", "shield"],
        "teamModes": ["default", "configured"],
        "normalizationPolicies": ["fribbels_max"],
    }


@pytest.fixture
def result():
    main = {"eidolon": 0, "lightConeId": None, "superimposition": None}
    speed = {
        "type": "Speed",
        "name": "SPD",
        "icon": "speed.webp",
        "is_percentage": False,
        "value": 140,
        "base_value": 100,
        "added_value": 40,
        "formatted_value": "140.00",
    }
    return {
        "requestId": "test-request",
        "engineRevision": "test-engine",
        "dataVersion": "test-data",
        "assumptionsVersion": "fribbels-max-v1",
        "inputHash": "input",
        "configurationHash": "config",
        "sourceProvider": "enka",
        "characterId": "1506",
        "mainCharacterUsed": {
            **main,
            "characterId": "1506",
            "icon": "hero.webp",
            "lightConeIcon": None,
        },
        "mainCharacterChanges": {
            "applied": False,
            "original": main,
            "effective": main,
            "changedFields": [],
            "affinitiveEidolonIds": [],
            "supportedAffinitiveEidolonIds": [],
        },
        "teamMode": "default",
        "normalizationPolicy": "fribbels_max",
        "assumptions": [],
        "warnings": [],
        "benchmark": {
            "mode": "dps",
            "metric": "comboDamage",
            "unit": "damage",
            "actualValue": 90,
            "baselineValue": 0,
            "benchmarkValue": 100,
            "perfectionValue": 150,
            "scorePercent": 90,
            "grade": "S",
            "eligibility": "eligible",
            "breakpointStatus": {"hardPassed": True, "failures": []},
            "effectiveSpeedTarget": 140,
        },
        "teamUsed": [],
        "primaryActionId": None,
        "primaryEntityId": None,
        "combatStats": {"Speed": speed},
        "deltaStats": {"Speed": {**speed, "delta_value": 10}},
        "relicScores": [
            {
                "type": 1,
                "slot": "head",
                "itemId": "61291",
                "setId": "129",
                "icon": None,
                "scorePercent": 80,
                "grade": "A",
                "mainStatCorrect": True,
            }
        ],
        "comboDamage": 90,
        "damageDistribution": [],
    }
