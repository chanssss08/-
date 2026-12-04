"""Regression: starting-XI absence must not block either M99 or M100 research."""
import tempfile
import unittest
from pathlib import Path

from model import assess_input_quality, analyze as legacy_analyze
from m100_engine import analyze as m100_analyze
from scripts.m100_release_gate import build
from test_m100_engine import envelope


class NoStartingLineupPolicyTests(unittest.TestCase):
    def test_legacy_core_does_not_use_starting_xi_as_a_feature(self):
        example = {
            "home_team": "H", "away_team": "A",
            "odds_1x2": {"H": 2.0, "D": 3.5, "A": 4.2},
            "xg_home": 1.5, "xg_away": 1.2,
        }
        without_xi = legacy_analyze(example)
        with_xi = legacy_analyze({**example, "lineups": {"unverified": True}})
        self.assertEqual(without_xi["probabilities"], with_xi["probabilities"])
        quality = assess_input_quality(example)
        self.assertNotIn("lineups", quality["missing"])
        # Backwards-compatible audit metadata is descriptive only, not a gate.
        self.assertFalse(quality["evidence"]["lineups_supplied"])
        self.assertFalse(any("lineup" in item.lower()
                             for item in without_xi["production_blockers"]))

    def test_m100_probabilities_ignore_starting_xi(self):
        baseline = envelope()
        output = m100_analyze(baseline)
        altered = dict(baseline)
        altered["lineups"] = {"home": ["fictional"], "away": []}
        other = m100_analyze(altered)
        self.assertEqual(output["research_forecast"], other["research_forecast"])
        self.assertEqual(output["recommendation_blockers"], other["recommendation_blockers"])
        self.assertFalse(any("lineup effects have not been estimated" in item.lower()
                             or "lineup_required" in item.lower()
                             for item in output["recommendation_blockers"]))

    def test_release_gate_does_not_require_starting_xi(self):
        with tempfile.TemporaryDirectory() as directory:
            report = build(Path(directory))
        self.assertFalse(report["production_gate_open"])
        self.assertIn("injury_effects_or_validated_ablation_missing", report["blockers"])
        self.assertFalse(any("lineup" in item.lower() for item in report["blockers"]))


if __name__ == "__main__":
    unittest.main()
