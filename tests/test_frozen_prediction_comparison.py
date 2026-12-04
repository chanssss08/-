from __future__ import annotations
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/compare_frozen_m99_predictions.py"
SPEC = importlib.util.spec_from_file_location("compare_frozen_m99_predictions", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def row(match_id, actual="H", h=0.7, d=0.2, a=0.1):
    return {"match_id": match_id, "actual": actual, "probabilities": {"H": h, "D": d, "A": a}}


class FrozenPredictionComparisonTests(unittest.TestCase):
    def test_better_probability_scores_are_reported_on_same_fixtures(self):
        old = {"m1": {"actual": "H", "probabilities": {"H": .5, "D": .3, "A": .2}}}
        new = {"m1": {"actual": "H", "probabilities": {"H": .8, "D": .1, "A": .1}}}
        report = MODULE.compare(old, new)
        self.assertEqual(report["matches"], 1)
        self.assertLess(report["delta_new_minus_old"]["log_loss"], 0)
        self.assertLess(report["delta_new_minus_old"]["brier_score"], 0)

    def test_fixture_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "fixture mismatch"):
            MODULE.compare({"m1": {"actual": "H", "probabilities": {"H": .7, "D": .2, "A": .1}}},
                           {"m2": {"actual": "H", "probabilities": {"H": .7, "D": .2, "A": .1}}})

    def test_duplicate_match_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "predictions.jsonl"
            line = json.dumps(row("m1"))
            path.write_text(line + "\n" + line + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate match_id"):
                MODULE.load_predictions(str(path))

    def test_probabilities_not_summing_to_one_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "predictions.jsonl"
            path.write_text(json.dumps(row("m1", h=.8, d=.2, a=.2)) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "sum to 1"):
                MODULE.load_predictions(str(path))

    def test_actual_result_mismatch_is_rejected(self):
        old = {"m1": {"actual": "H", "probabilities": {"H": .7, "D": .2, "A": .1}}}
        new = {"m1": {"actual": "A", "probabilities": {"H": .7, "D": .2, "A": .1}}}
        with self.assertRaisesRegex(ValueError, "actual result mismatch"):
            MODULE.compare(old, new)


if __name__ == "__main__":
    unittest.main()
