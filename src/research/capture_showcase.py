"""Capture all featured Enka builds and independent owner HoYoLAB counterparts.

Run from the repository root: py -3.12 -B src/research/capture_showcase.py
Uses existing offline assets. Network reads only; no identity or credentials retained.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
RUNS = HERE.parent / "runs"
HOYO = Path(r"C:\VS-code\hoyo-py")
sys.path.insert(0, str(HOYO / "src"))

from hoyo.core.locale import Language
from hoyo.core.models import AssetPolicy
from hoyo.games.hsr import endpoints
from hoyo.games.hsr.assets.store import AssetStore
from hoyo.games.hsr.client import HSRClient
from hoyo.games.hsr.enka_client import EnkaHSRClient
from hoyo.games.hsr.parsers.characters import numeric, parse_enka_characters, parse_owner_characters

PROPERTY_KEYS = {
    27: "HPDelta", 29: "AttackDelta", 31: "DefenceDelta",
    32: "HPAddedRatio", 33: "AttackAddedRatio", 34: "DefenceAddedRatio",
    51: "SpeedDelta", 52: "CriticalChanceBase", 53: "CriticalDamageBase",
    56: "StatusProbabilityBase", 57: "StatusResistanceBase", 59: "BreakDamageAddedRatioBase",
}
ALIASES = {
    "CriticalChance": "CriticalChanceBase", "CriticalDamage": "CriticalDamageBase",
    "StatusProbability": "StatusProbabilityBase", "StatusResistance": "StatusResistanceBase",
    "BreakDamageAddedRatio": "BreakDamageAddedRatioBase",
}


def safe_error(error: Exception) -> dict[str, Any]:
    return {"errorType": type(error).__name__, "status": getattr(error, "status", None),
            "retcode": getattr(error, "retcode", None)}


def raw_enka_projection(raw: dict[str, Any]) -> dict[str, Any]:
    keys = ("avatarId", "level", "promotion", "rank", "enhancedId", "enhanceId",
            "equipment", "relicList", "skillTreeList", "exRankList")
    return {key: raw[key] for key in keys if key in raw}


def raw_owner_projection(raw: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "name", "level", "rank", "rarity", "base_type", "element",
            "cur_enhanced_id", "equip", "relics", "ornaments", "properties", "skills")
    return {key: raw[key] for key in keys if key in raw}


def model_projection(character: Any) -> dict[str, Any]:
    # Preserve every updated field so downstream request examples exercise the
    # actual SDK schema rather than the historical reduced projection.
    return character.model_dump(mode="json")


def canonical_stat(kind: str) -> str:
    return ALIASES.get(kind, kind)


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def normalized_equipment(raw: dict[str, Any], provider: str) -> dict[str, Any] | None:
    equipment = raw.get("equipment" if provider == "enka" else "equip")
    if not equipment or not int(equipment.get("tid" if provider == "enka" else "id", 0)):
        return None
    return {"id": int(equipment["tid" if provider == "enka" else "id"]),
            "level": equipment.get("level"), "superimposition": equipment.get("rank")}


def match_builds(enka_raw: dict[str, Any], enka_model: dict[str, Any],
                 owner_raw: dict[str, Any], owner_model: dict[str, Any],
                 affixes: dict[str, Any]) -> dict[str, Any]:
    owner_relics = owner_raw.get("relics", []) + owner_raw.get("ornaments", [])
    model_by_slot = {int(item["type"]): item for item in enka_model["relics"]}
    owner_model_by_slot = {int(item["type"]): item for item in owner_model["relics"]}
    raw_by_item = {int(item["tid"]): item for item in enka_raw.get("relicList", [])}
    slots = []
    for slot, enka_relic_model in sorted(model_by_slot.items()):
        item_id = int(enka_relic_model["id"])
        enka_relic_raw = raw_by_item[item_id]
        owner_relic = next((item for item in owner_relics if int(item["pos"]) == slot), None)
        if owner_relic is None:
            slots.append({"slot": slot, "itemId": item_id, "ownerMissing": True, "identityEqual": False})
            continue
        native_properties = [prop for prop in owner_relic.get("properties", []) if not prop.get("is_preview", False)]
        exact_substats = {}
        lookup = affixes[str(enka_relic_model["rarity"])]["affixes"]
        for affix in enka_relic_raw.get("subAffixList", []):
            config = lookup[str(affix["affixId"])]
            exact_substats[canonical_stat(config["property"])] = {
                "count": affix.get("cnt", affix.get("count", 0)),
                "value": config["base"] * affix.get("cnt", affix.get("count", 0)) + config["step"] * affix.get("step", 0),
            }
        owner_substats = {canonical_stat(PROPERTY_KEYS.get(prop["property_type"], f"unknown:{prop['property_type']}")): prop for prop in native_properties}
        common = exact_substats.keys() & owner_substats.keys()
        counts_equal = exact_substats.keys() == owner_substats.keys() and all(exact_substats[key]["count"] == owner_substats[key].get("times") for key in common)
        compatible = []
        for key in sorted(common):
            text = str(owner_substats[key]["value"])
            display_text = text.rstrip("%")
            digits = len(display_text.split(".")[1]) if "." in display_text else 0
            scale = 100 if text.endswith("%") else 1
            expected = exact_substats[key]["value"] * scale
            lower = float(display_text)
            width = 10 ** -digits
            compatible.append({"stat": key, "displayCompatible": lower - 1e-5 <= expected < lower + width + 1e-5})
        slots.append({
            "slot": slot, "itemId": item_id, "level": enka_relic_model["level"],
            "ownerItemId": owner_relic["id"], "ownerLevel": owner_relic["level"],
            "identityEqual": item_id == int(owner_relic["id"]) and enka_relic_model["level"] == owner_relic["level"],
            "mainStatTypeEqual": slot in owner_model_by_slot and canonical_stat(enka_relic_model["stats"][0]["type"]) == canonical_stat(owner_model_by_slot[slot]["stats"][0]["type"]),
            "substatTypesEqual": exact_substats.keys() == owner_substats.keys(),
            "rollCountsEqual": counts_equal,
            "displayCompatible": len(common) == len(exact_substats) == len(owner_substats) and all(item["displayCompatible"] for item in compatible),
            "previewCount": sum(bool(prop.get("is_preview")) for prop in owner_relic.get("properties", [])),
            "substatCompatibility": compatible,
        })
    enka_fingerprint = {"equipment": normalized_equipment(enka_raw, "enka"),
                        "relicIdentity": [(slot, model["id"], model["level"]) for slot, model in sorted(model_by_slot.items())]}
    owner_fingerprint = {"equipment": normalized_equipment(owner_raw, "hoyolab"),
                        "relicIdentity": sorted((int(item["pos"]), item["id"], item["level"]) for item in owner_relics)}
    same_observed_build = (enka_fingerprint == owner_fingerprint
                           and enka_raw.get("rank", 0) == owner_raw.get("rank", 0)
                           and int(enka_raw.get("enhancedId", 0) or 0) == int(owner_raw.get("cur_enhanced_id", 0) or 0)
                           and all(item.get("mainStatTypeEqual", False) and item.get("rollCountsEqual", False) and item.get("displayCompatible", False) for item in slots))
    return {
        "equipmentIdentityEqual": normalized_equipment(enka_raw, "enka") == normalized_equipment(owner_raw, "hoyolab"),
        "eidolonEqual": enka_raw.get("rank", 0) == owner_raw.get("rank", 0),
        "kitEqual": int(enka_raw.get("enhancedId", 0) or 0) == int(owner_raw.get("cur_enhanced_id", 0) or 0),
        "levelEqual": enka_raw.get("level") == owner_raw.get("level"),
        "sameObservedBuild": same_observed_build,
        "enkaIdentityFingerprint": digest(enka_fingerprint),
        "hoyolabIdentityFingerprint": digest(owner_fingerprint),
        "relicSlots": slots,
        "notes": ["Item ID is a template, not an immutable relic instance. Same observed identity, counts and displayed-value compatibility are evidence of matching builds; upstream showcase freshness can differ."],
    }


def producer_issue_examples(owner_raw_by_id: dict[int, dict[str, Any]], owner_models: dict[int, Any],
                            enka_models: dict[int, Any], featured_ids: set[int]) -> dict[str, Any]:
    previews = []
    for base_id, raw in owner_raw_by_id.items():
        modeled_by_item = {int(relic.id): relic for relic in owner_models[base_id].relics}
        for relic in raw.get("relics", []) + raw.get("ornaments", []):
            if not any(prop.get("is_preview", False) for prop in relic.get("properties", [])):
                continue
            model = modeled_by_item.get(int(relic["id"]))
            previews.append({"baseId": str(base_id), "itemId": relic["id"], "level": relic["level"], "slot": relic["pos"],
                "rawProperties": relic.get("properties", []),
                "modeledSubstats": [{"type": str(stat.type), "value": stat.value, "hasPreviewField": "is_preview" in stat.model_dump()} for stat in model.sub_stats] if model else [],
                "modeledReportedRollCounts": model.reported_roll_counts if model else [],
            })
    formatting = []
    for base_id in sorted(featured_ids):
        character = enka_models[base_id]
        for relic in character.relics:
            for stat in relic.stats:
                if str(stat.type) == "SpeedDelta":
                    displayed = float(stat.formatted_value)
                    target = math.floor((stat.value + 1e-9) * 100) / 100
                    if abs(displayed - target) > 1e-9:
                        formatting.append({"baseId": str(base_id), "itemId": relic.id, "type": str(stat.type),
                                           "numericValue": stat.value, "formattedValue": stat.formatted_value,
                                           "expectedTwoDecimalFloor": str(target)})
    return {
        "previewExamples": previews,
        "ownerSetPlaceholderCount": sum(relic.set_id == 0 for base_id in featured_ids for relic in owner_models[base_id].relics),
        "ownerFeaturedRelicCount": sum(len(owner_models[base_id].relics) for base_id in featured_ids),
        "enkaVariantExamples": [{"baseId": str(base_id), "modeledEnhanced": enka_models[base_id].enhanced,
                                  "modeledEnhancementId": enka_models[base_id].enhancement_id,
                                  "retainedRawEnhancedId": (enka_models[base_id].model_extra or {}).get("enhancedId")}
                                 for base_id in sorted(featured_ids) if (enka_models[base_id].model_extra or {}).get("enhancedId")],
        "speedFormatterExamples": formatting,
    }


async def main() -> None:
    RUNS.mkdir(exist_ok=True)
    output: dict[str, Any] = {"capturedOn": datetime.now(UTC).isoformat(), "clientDate": "2026-12-11",
        "credentialsOmitted": True, "identityOmitted": True, "readOnly": True, "pairs": []}
    owner_assets = AssetStore(HOYO / ".hoyo_cache/hsr/modern")
    enka_assets = AssetStore(HOYO / ".hoyo_cache/hsr/modern")
    async with HSRClient(env_file=HOYO / ".env", timeout=20, max_retries=0, asset_store=owner_assets) as owner:
        uid = owner.game_uid
        identity = owner._identity(uid, owner._credentials, None, "owner")
        async with EnkaHSRClient(timeout=20, max_retries=0, asset_store=enka_assets) as enka:
            await asyncio.gather(owner.load_assets(), enka.load_assets())
            raw_owner, raw_enka = await asyncio.gather(
                owner._api.fetch(endpoints.CHARACTERS, identity, {"need_wiki": "true"}, ttl=0),
                enka._fetch_raw(uid), return_exceptions=True,
            )
    if isinstance(raw_owner, Exception) or isinstance(raw_enka, Exception):
        output["sources"] = {"hoyolab": safe_error(raw_owner) if isinstance(raw_owner, Exception) else {"success": True},
                             "enka": safe_error(raw_enka) if isinstance(raw_enka, Exception) else {"success": True}}
        (RUNS / "showcase-capture.failure.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
        print(json.dumps(output["sources"]))
        raise SystemExit(1)
    normalized_owner = parse_owner_characters(raw_owner, uid, Language.ENGLISH, AssetPolicy.BEST_EFFORT, assets=owner_assets)
    normalized_enka = parse_enka_characters(raw_enka, Language.ENGLISH, enka_assets, AssetPolicy.BEST_EFFORT)
    owner_raw_by_id = {int(item["id"]): item for item in raw_owner["avatar_list"]}
    owner_models = {int(item.id): item for item in normalized_owner.characters}
    enka_models = {int(item.id): item for item in normalized_enka.characters}
    output["sources"] = {"enka": {"success": True, "ttl": raw_enka.get("ttl"), "avatarCount": len(normalized_enka.characters)},
        "hoyolab": {"success": True, "avatarCount": len(normalized_owner.characters)},
        "assetVersion": owner_assets.version,
        "precisionPolicy": "Enka exact affix values and HoYoLAB own displayed values remain independent; no provider cross-fill."}
    affixes = json.loads((REPO / "hsr-optimizer/src/data/relic_sub_affixes.json").read_text(encoding="utf-8"))
    seen = set()
    for enka_raw in raw_enka["detailInfo"].get("avatarDetailList", []):
        if not enka_raw:
            continue
        base_id = int(enka_raw["avatarId"])
        engine_id = str(base_id) + (f"b{enka_raw['enhancedId']}" if enka_raw.get("enhancedId") else "")
        if engine_id in seen:
            continue
        seen.add(engine_id)
        enka_model = model_projection(enka_models[base_id])
        pair = {"baseId": str(base_id), "engineId": engine_id, "name": enka_model["name"],
                "enka": {"raw": raw_enka_projection(enka_raw), "model": enka_model}, "hoyolab": None,
                "matching": {"ownerMissing": True}}
        if base_id in owner_raw_by_id and base_id in owner_models:
            owner_raw = owner_raw_by_id[base_id]
            owner_model = model_projection(owner_models[base_id])
            pair["hoyolab"] = {"raw": raw_owner_projection(owner_raw), "model": owner_model}
            pair["matching"] = match_builds(enka_raw, enka_model, owner_raw, owner_model, affixes)
        output["pairs"].append(pair)
    featured_ids = {int(pair["baseId"]) for pair in output["pairs"] if pair["hoyolab"] is not None}
    output["producerIssues"] = producer_issue_examples(owner_raw_by_id, owner_models, enka_models, featured_ids)
    output["sdkRevision"] = "updated local hoyo-py"
    output["sources"]["precisionPolicy"] = "Each provider retains its own reported numeric values; no affix-step invention or provider cross-fill."
    serialized = json.dumps(output, indent=2, ensure_ascii=False)
    if uid and str(uid) in serialized:
        raise RuntimeError("Capture identity check failed")
    pending = RUNS / "showcase-pairs.pending.json"
    pending.write_text(serialized + "\n", encoding="utf-8")
    pending.replace(RUNS / "showcase-pairs.sanitized.json")
    print(json.dumps({"pairCount": len(output["pairs"]), "matchedOwnerCount": sum(pair["hoyolab"] is not None for pair in output["pairs"]),
        "sameObservedBuildCount": sum(pair["matching"].get("sameObservedBuild", False) for pair in output["pairs"]),
        "characters": [{"engineId": pair["engineId"], "name": pair["name"], "sameObservedBuild": pair["matching"].get("sameObservedBuild")} for pair in output["pairs"]]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except SystemExit:
        raise
    except Exception as error:
        print(json.dumps({"captureFailed": safe_error(error), "credentialsAndIdentityOmitted": True}))
        raise SystemExit(1)
