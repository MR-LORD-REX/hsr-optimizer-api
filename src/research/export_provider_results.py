"""Export independently simulated provider results and a precision-aware diff.

Run after capture_showcase.py and run-provider-comparison.mjs. No credentials or
player identity are retained. Tolerances are reporting policy, not guarantees
that grade or breakpoint discontinuities can be ignored.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
REPO = SRC.parent
RUNS = SRC / "runs"


def write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def numeric_diff(enka: float, hoyo: float, absolute_tolerance: float | None = None,
                 relative_tolerance: float | None = None) -> dict:
    difference = hoyo - enka
    relative = difference / abs(enka) * 100 if enka else None
    result = {"enka": enka, "hoyo": hoyo, "difference": difference,
              "relativeDifferencePercent": relative}
    if absolute_tolerance is not None:
        result["absoluteTolerance"] = absolute_tolerance
        result["withinAbsoluteTolerance"] = abs(difference) <= absolute_tolerance
    if relative_tolerance is not None:
        result["relativeTolerancePercent"] = relative_tolerance
        result["withinRelativeTolerance"] = relative is not None and abs(relative) <= relative_tolerance
    return result


def main() -> None:
    capture = json.loads((RUNS / "showcase-pairs.sanitized.json").read_text(encoding="utf-8"))
    report = json.loads((RUNS / "provider-score-comparison.json").read_text(encoding="utf-8"))
    commit = subprocess.check_output(["git", "-C", str(REPO / "hsr-optimizer"), "rev-parse", "HEAD"], text=True).strip()
    sdk_commit = subprocess.check_output(["git", "-C", r"C:\VS-code\hoyo-py", "rev-parse", "HEAD"], text=True).strip()
    common = {"clientDate": "2026-12-11", "capturedAt": capture["capturedOn"],
              "optimizerVersion": report["optimizerVersion"], "dataVersion": report["dataVersion"],
              "optimizerCommit": commit, "hoyoPyCommit": sdk_commit,
              "identityOmitted": True, "credentialsOmitted": True,
              "method": "Independent normalized provider values; same effective kits/eidolons/affinity/lightcones/superimpositions/default teams/sets. Native raw Enka controls. Max-level benchmark assumptions."}
    providers = {name: {**common, "provider": name, "characters": []} for name in ("enka", "hoyolab")}
    tolerances = {"benchmarkScoreAbsolutePercentagePoints": 5,
                  "comboDamageRelativePercent": 2, "relicScoreAbsolutePoints": 5,
                  "combatSpeedAbsolute": 5,
                  "policy": "Informational comparison thresholds chosen for coarse HoYoLAB displays. Breakpoint and grade changes are always reported independently. These thresholds do not guarantee exact parity or production correctness for arbitrary builds."}
    differences = []
    for row in report["rows"]:
        pair = next(pair for pair in capture["pairs"] if pair["engineId"] == row["engineId"])
        if pair["hoyolab"] is None:
            continue
        for provider in providers:
            providers[provider]["characters"].append({"id": row["engineId"], "baseId": row["baseId"], "name": row["name"],
                "relicScores": row["relicScores"][provider],
                "benchmarks": [{"mode": mode["mode"], **mode[provider]} for mode in row["benchmarks"]]})
        stats = []
        for enka_relic in pair["enka"]["model"]["relics"]:
            hoyo_relic = next(relic for relic in pair["hoyolab"]["model"]["relics"] if relic["type"] == enka_relic["type"])
            aliases = {"CriticalChanceBase": "CriticalChance", "CriticalDamageBase": "CriticalDamage",
                       "StatusProbabilityBase": "StatusProbability", "StatusResistanceBase": "StatusResistance",
                       "BreakDamageAddedRatioBase": "BreakDamageAddedRatio"}
            for enka_stat in enka_relic["stats"][1:]:
                kind = aliases.get(enka_stat["type"], enka_stat["type"])
                hoyo_stat = next((stat for stat in hoyo_relic["stats"][1:] if aliases.get(stat["type"], stat["type"]) == kind), None)
                if hoyo_stat:
                    stats.append({"slot": enka_relic["type"], "stat": kind,
                                  "unit": "ratio" if enka_stat["is_percentage"] else "flat",
                                  **numeric_diff(enka_stat["value"], hoyo_stat["value"]),
                                  "hoyoRawValue": hoyo_stat.get("raw_value"),
                                  "enkaRollCount": enka_stat.get("roll_count"),
                                  "hoyoRollCount": hoyo_stat.get("roll_count")})
        modes = []
        for mode in row["benchmarks"]:
            enka, hoyo = mode["enka"], mode["hoyolab"]
            modes.append({"mode": mode["mode"],
                "benchmarkScore": numeric_diff(enka["scorePercent"], hoyo["scorePercent"], 5),
                "comboDamage": numeric_diff(enka["comboDamage"], hoyo["comboDamage"], relative_tolerance=2),
                "combatSpeed": numeric_diff(enka["combatSpeed"], hoyo["combatSpeed"], 5),
                "grade": {"enka": enka["grade"], "hoyo": hoyo["grade"], "equal": enka["grade"] == hoyo["grade"]},
                "publicProjection": {"enka": enka["publicProjection"], "hoyo": hoyo["publicProjection"]},
                "hardBreakpointClassificationEqual": [(b["stat"], b["met"]) for b in enka["hardBreakpoints"]] == [(b["stat"], b["met"]) for b in hoyo["hardBreakpoints"]],
                "references": {key: numeric_diff(enka["references"][key], hoyo["references"][key]) for key in enka["references"]},
                "combatStats": {key: numeric_diff(value, hoyo["combatStats"][key]) for key, value in enka["combatStats"].items() if isinstance(value, (int, float)) and not isinstance(value, bool) and isinstance(hoyo["combatStats"].get(key), (int, float))},
                "nativeEnkaControl": mode["nativeEnkaControl"]["directVsNative"]})
        relic_scores = [{"slot": relic["slot"], "itemId": relic["itemId"],
                         "score": numeric_diff(relic["score"]["enka"], relic["score"]["hoyolab"], 5),
                         "grade": {"enka": relic["enkaGrade"], "hoyo": relic["hoyolabGrade"], "equal": relic["gradeEqual"]}}
                        for relic in row["relicScores"]["comparison"]["relics"]]
        differences.append({"id": row["engineId"], "baseId": row["baseId"], "name": row["name"],
                            "matching": row["matching"], "inputSubstats": stats,
                            "benchmarks": modes, "relicScores": relic_scores,
                            "meanRelicScore": row["relicScores"]["comparison"]["totalScore"]})
    mode_diffs = [mode for row in differences for mode in row["benchmarks"]]
    relic_diffs = [relic for row in differences for relic in row["relicScores"]]
    summary = {**report["summary"],
               "withinBenchmarkTolerancePairs": sum(mode["benchmarkScore"]["withinAbsoluteTolerance"] for mode in mode_diffs),
               "withinComboDamageTolerancePairs": sum(mode["comboDamage"]["withinRelativeTolerance"] for mode in mode_diffs),
               "withinRelicScoreTolerancePairs": sum(relic["score"]["withinAbsoluteTolerance"] for relic in relic_diffs),
               "breakpointClassificationChanges": sum(not mode["hardBreakpointClassificationEqual"] for mode in mode_diffs),
               "previewSubstatsInFeaturedBuilds": sum(prop.get("is_preview", False) for pair in capture["pairs"] if pair["hoyolab"] for relic in pair["hoyolab"]["raw"].get("relics", []) + pair["hoyolab"]["raw"].get("ornaments", []) for prop in relic.get("properties", [])),
               "ownerSetPlaceholders": capture["producerIssues"]["ownerSetPlaceholderCount"],
               "affinityEx1Compared": any(pair["engineId"] == "1308" and pair["enka"]["model"]["affinitive_eidolons"] for pair in capture["pairs"])}
    diff = {**common, "tolerances": tolerances, "summary": summary, "characters": differences,
            "remainingProducerIssues": capture["producerIssues"], "configuredSetProbe": report["configuredSetProbe"],
            "assertionsPassed": report["assertionsPassed"]}
    write(SRC / "enka.json", providers["enka"])
    write(SRC / "hoyo.json", providers["hoyolab"])
    write(SRC / "diff.json", diff)
    lines = ["# Updated Enka / HoYoLAB simulation comparison", "", "Checked **11 December 2026** with the updated local `hoyo-py` and pinned Fribbels optimizer.", "",
        f"Fresh live capture found **{len(differences)}/{capture['sources']['enka']['avatarCount']} common showcase characters**, all with the same observed equipment, eidolons and kit. Each provider supplied its own numeric relic values; no provider cross-fill or inferred exact HoYoLAB step values were used.", "",
        f"Completed **{summary['completedFullBenchmarks']} full benchmark runs**, including native raw Enka controls, and compared **{summary['scoredRelicPairs']} equipped relic pairs**. Every available mode for these showcase characters was exercised. Acheron's affinitive EX1 is now applied in both sources.", "",
        f"The largest unpenalized Combo DMG difference was **{summary['maxAbsoluteComboDamageRelativeDifferencePercent']:.4f}%**. Among fully eligible configurations, the largest benchmark difference was **{summary['maxAbsoluteEligibleBenchmarkPercentagePointDifference']:.4f} percentage points**. The largest relic-score difference was **{summary['maxAbsoluteRelicScoreDifference']:.1f} points**; **{summary['changedRelicGrades']}/{summary['scoredRelicPairs']} relic grades** changed.", "",
        "HoYoLAB displays truncate individual substats. Summing those values independently can lose several SPD points even when the character's displayed total SPD is closer to Enka. Matching the source final stat by inventing affix steps would conceal this uncertainty. Benchmarks match their reference SPD independently, so precision can also alter reference damage.", "", "## Actual results", ""]
    for row in differences:
        for mode in row["benchmarks"]:
            score = mode["benchmarkScore"]
            combo = mode["comboDamage"]
            speed = mode["combatSpeed"]
            grades = mode["grade"]
            lines.append(f"- **{row['name']} `{row['id']}`:** benchmark {score['enka']:.4f}% → {score['hoyo']:.4f}% ({score['difference']:+.4f} points), grade {grades['enka']} → {grades['hoyo']}; Combo DMG {combo['relativeDifferencePercent']:+.4f}%; combat SPD {speed['enka']:.4f} → {speed['hoyo']:.4f}.")
    lines += ["", "## Interpretation and remaining issues", "",
        "Five percentage points for benchmark/relic score and 2% relative Combo DMG are informational reporting tolerances, recorded in `diff.json`; they are not guarantees for arbitrary builds. Cyrene exceeds both numerical tolerances: reconstructed SPD 189.2121 → 186.3120 changes her floored `floor(min(60, SPD - 180)) * 0.02` trace scaling from 18% to 12%, amplifying the source precision loss. Both still meet the 180 SPD hard breakpoint. The current pinned snapshot therefore invalidates the previous report's claim that Cyrene receives a zero-output penalty. Kafka still receives a scaled EHR penalty, with positive scores preserved. All eight source pairs return finite benchmark results.", "",
        "The updated SDK now resolves HoYoLAB set IDs/names and both sources' enhanced kits, exposes per-substat roll counts, and fixes the observed SPD formatter boundary cases. No featured relic has a preview substat. Three unlevelled owner relics outside the showcase still include `is_preview=true` in raw HoYoLAB data while the model loses that flag and counts the preview as an equipped substat. An API accepting only the normalized model cannot safely repair that case without producer support or rejecting/warning on affected unlevelled builds.", "",
        "HoYoLAB `times` and normalized `roll_count` include the initial contribution plus upgrade rolls. HoYoLAB still supplies no exact Enka-style `step` quality information. Counts and rounded values do not uniquely determine affix steps; retain those as unknown. Item IDs are templates, so matching identity/counts/display compatibility is evidence of the same observed build rather than a globally unique relic instance.", "",
        "Files: [enka.json](enka.json), [hoyo.json](hoyo.json), [diff.json](diff.json). Full sanitized SDK inputs and raw equipment projections are retained in [showcase-pairs.sanitized.json](runs/showcase-pairs.sanitized.json). Results omit UID, player identity and credentials.", "",
        "Research relic-grade controls use `verified=true` for independently fetched official builds, matching the raw Enka converter. Production uses `verified=false` for submitted JSON, so Aeon-only grade eligibility can differ; numeric scores and damage should match. The compiled-worker verifier checks all 16 provider runs against the independent numeric controls and ensures provider identity does not change each pair's simulation configuration hash.", "", "## Reproduce", "", "```powershell", "py -3.12 -B src/research/capture_showcase.py", "node src/research/run-provider-comparison.mjs", "py -3.12 -B src/research/export_provider_results.py", "py -3.12 -B src/research/test_capture_hypotheses.py", "npm --prefix src run build", "node src/research/verify_worker_comparison.mjs", "```", "",
        f"Numerical runner passed **{report['assertionsPassed']} assertions**, including independent exact-kit/affinity forms, finite results, native Enka benchmark/relic controls and one supported teammate-set effect. This capture verifies these builds and available modes; it does not establish universal precision parity, future kit correctness, worker cancellation/concurrency or Docker deployment.", ""]
    (SRC / "provider-comparison.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=True))


if __name__ == "__main__":
    main()
