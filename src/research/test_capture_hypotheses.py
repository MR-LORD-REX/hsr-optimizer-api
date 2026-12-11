"""Offline checks for the updated live capture and independent simulations.

Run: py -3.12 -B src/research/test_capture_hypotheses.py
Comparison thresholds are reporting tolerances rather than test thresholds.
Precision-sensitive output outside tolerance must remain visible to consumers.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent


class CaptureHypotheses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capture = json.loads((HERE.parent / "runs/showcase-pairs.sanitized.json").read_text(encoding="utf-8"))
        cls.report = json.loads((HERE.parent / "runs/provider-score-comparison.json").read_text(encoding="utf-8"))

    def test_common_showcase_builds_have_matching_owner_equipment(self):
        pairs = self.capture["pairs"]
        self.assertEqual(len(pairs), self.capture["sources"]["enka"]["avatarCount"])
        self.assertGreater(len(pairs), 0)
        for pair in pairs:
            if pair["hoyolab"] is None:
                continue
            self.assertTrue(pair["matching"]["sameObservedBuild"])
            self.assertEqual(len(pair["matching"]["relicSlots"]), 6)
            self.assertTrue(all(slot["rollCountsEqual"] for slot in pair["matching"]["relicSlots"]))
            self.assertTrue(all(slot["mainStatTypeEqual"] for slot in pair["matching"]["relicSlots"]))

    def test_updated_sdk_resolves_sets_roll_counts_and_enhanced_kits(self):
        for pair in self.capture["pairs"]:
            if pair["hoyolab"] is None:
                continue
            for provider in ("enka", "hoyolab"):
                model = pair[provider]["model"]
                kit = str(model["id"]) + (f"b{model['enhancement_id']}" if model["enhancement_id"] else "")
                self.assertEqual(kit, pair["engineId"])
                for relic in model["relics"]:
                    self.assertIsInstance(relic["set_id"], int)
                    self.assertGreater(relic["set_id"], 0)
                    self.assertTrue(relic["set_name"])
                    self.assertTrue(all(isinstance(stat["roll_count"], int) for stat in relic["sub_stats"]))
                    self.assertEqual(relic["sub_stats"], relic["stats"][1:])
                self.assertIn("equipped_relic_sets", model)
                self.assertIn("equipped_planar_sets", model)
                self.assertIn("preferred_stats", model)

    def test_provider_numeric_precision_is_preserved_independently(self):
        pair = next(pair for pair in self.capture["pairs"] if pair["engineId"] == "1506")
        self.assertEqual(pair["hoyolab"]["model"]["stats"]["Speed"]["value"], 204.0)
        self.assertAlmostEqual(pair["enka"]["model"]["stats"]["Speed"]["value"], 204.932)
        aliases = {
            "CriticalChanceBase": "CriticalChance", "CriticalDamageBase": "CriticalDamage",
            "StatusProbabilityBase": "StatusProbability", "StatusResistanceBase": "StatusResistance",
            "BreakDamageAddedRatioBase": "BreakDamageAddedRatio",
        }
        owner_by_slot = {relic["type"]: relic for relic in pair["hoyolab"]["model"]["relics"]}
        differences = []
        for relic in pair["enka"]["model"]["relics"]:
            owner = {aliases.get(stat["type"], stat["type"]): stat["value"]
                     for stat in owner_by_slot[relic["type"]]["stats"][1:]}
            differences.extend(stat["value"] - owner[aliases.get(stat["type"], stat["type"])]
                               for stat in relic["stats"][1:])
        self.assertTrue(any(difference != 0 for difference in differences))
        row = next(row for row in self.report["rows"] if row["engineId"] == "1506")
        self.assertAlmostEqual(row["benchmarks"][0]["hoyolab"]["combatSpeed"], 202.8319549560547)

    def test_affinitive_eidolon_survives_both_sources(self):
        pair = next(pair for pair in self.capture["pairs"] if pair["engineId"] == "1308")
        for provider in ("enka", "hoyolab"):
            self.assertIn(130801, [eidolon["id"] for eidolon in pair[provider]["model"]["affinitive_eidolons"] if eidolon["unlocked"]])
        row = next(row for row in self.report["rows"] if row["engineId"] == "1308")
        for provider in ("enka", "hoyolab"):
            self.assertEqual(row["benchmarks"][0][provider]["effectiveMain"]["characterEx"], 1)

    def test_preview_risk_is_separate_from_featured_comparison(self):
        self.assertEqual(sum(slot["previewCount"] for pair in self.capture["pairs"]
                             for slot in pair["matching"]["relicSlots"]), 0)
        examples = self.capture["producerIssues"]["previewExamples"]
        self.assertGreater(len(examples), 0)
        for example in examples:
            self.assertTrue(any(prop.get("is_preview") for prop in example["rawProperties"]))
            self.assertNotIn(example["baseId"], {pair["baseId"] for pair in self.capture["pairs"]})

    def test_float_speed_formatter_old_boundary_cases_are_fixed(self):
        self.assertEqual(self.capture["producerIssues"]["speedFormatterExamples"], [])
        observed = [stat for pair in self.capture["pairs"] for relic in pair["enka"]["model"]["relics"] for stat in relic["stats"] if stat["type"] == "SpeedDelta"]
        self.assertTrue(any(abs(stat["value"] - 2.3) < 1e-9 and stat["formatted_value"] == "2.30" for stat in observed))

    def test_all_common_characters_have_finite_results_and_native_controls(self):
        common_ids = {pair["engineId"] for pair in self.capture["pairs"] if pair["hoyolab"] is not None}
        self.assertEqual({row["engineId"] for row in self.report["rows"]}, common_ids)
        for row in self.report["rows"]:
            for provider in ("enka", "hoyolab"):
                self.assertEqual(len(row["relicScores"][provider]["relics"]), 6)
                for mode in row["benchmarks"]:
                    self.assertTrue(math.isfinite(mode[provider]["comboDamage"]))
                    self.assertTrue(all(math.isfinite(value) for value in mode[provider]["references"].values()))
            for mode in row["benchmarks"]:
                control = mode["nativeEnkaControl"]["directVsNative"]
                self.assertLess(abs(control["comboDamage"]["relativePercent"]), 0.002)
                self.assertLess(abs(control["scorePercentagePointDifference"]), 0.02)

    def test_precision_sensitive_output_is_reported_even_outside_tolerance(self):
        cyrene = next(row for row in self.report["rows"] if row["engineId"] == "1415")
        mode = cyrene["benchmarks"][0]
        self.assertGreater(abs(mode["comparison"]["scorePercentagePointDifference"]), 5)
        self.assertGreater(abs(mode["comparison"]["comboDamage"]["relativePercent"]), 2)
        self.assertEqual(mode["enka"]["breakpointFailures"], [])
        self.assertEqual(mode["hoyolab"]["breakpointFailures"], [])
        self.assertEqual(mode["enka"]["publicProjection"]["status"], "scored")
        self.assertEqual(mode["hoyolab"]["publicProjection"]["status"], "scored")


if __name__ == "__main__":
    unittest.main(verbosity=2)
