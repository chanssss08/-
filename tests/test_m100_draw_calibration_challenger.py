"""Leakage, conservation and non-promotion checks for the draw challenger."""
from __future__ import annotations

import copy
from datetime import date, timedelta
import unittest

from m100_draw_challenger import (
    reweight_draw_matrix, reweight_draw_probabilities,
)
from scripts.m100_draw_calibration_challenger import evaluate_draw_challenger

START = "2025-01-01"
SPLIT = "2025-03-22"
END = "2025-06-29"


def cases(n=180):
    return [{"match_id": "fixture-" + str(i), "competition": "league",
             "date": (date(2025, 1, 1) + timedelta(days=i)).isoformat(),
             "actual": ("D" if i % 5 in (0, 1) else "H" if i % 5 in (2, 3) else "A"),
             "model": {"H": 0.4, "D": 0.23, "A": 0.37}}
            for i in range(n)]


def run(rows):
    return evaluate_draw_challenger(rows, calibration_start=START,
                                    evaluation_start=SPLIT, evaluation_end=END)


class DrawReweightTests(unittest.TestCase):
    def test_zero_shift_identity_and_positive_draw_shift(self):
        p = {"H": .43, "D": .25, "A": .32}
        q = reweight_draw_probabilities(p, 0)
        for k in p:
            self.assertAlmostEqual(p[k], q[k])
        up = reweight_draw_probabilities(p, .8)
        self.assertGreater(up["D"], p["D"])
        self.assertAlmostEqual(up["H"] / up["A"], p["H"] / p["A"])
        self.assertAlmostEqual(sum(up.values()), 1)
        self.assertLess(reweight_draw_probabilities(p, -.8)["D"], p["D"])

    def test_score_matrix_and_three_way_projections_stay_coherent(self):
        m = [[0.] * 31 for _ in range(31)]
        m[0][0], m[1][0], m[0][1], m[1][1] = .15, .35, .30, .20
        transformed = reweight_draw_matrix(m, .8)
        self.assertAlmostEqual(sum(map(sum, transformed)), 1)
        self.assertAlmostEqual(transformed[1][0] / transformed[0][1], .35 / .30)
        p = {"H": .35, "D": .35, "A": .30}
        q = reweight_draw_probabilities(p, .8)
        actual = {"H": 0, "D": 0, "A": 0}
        for h, row in enumerate(transformed):
            for a, mass in enumerate(row):
                actual["H" if h > a else "A" if a > h else "D"] += mass
        for k in q:
            self.assertAlmostEqual(q[k], actual[k], places=10)
        self.assertEqual(reweight_draw_matrix(m, 0.0), m)
        self.assertEqual(m[1][1], .20)

    def test_draw_shift_changes_totals_and_handicap_from_shared_matrix(self):
        m = [[0.] * 31 for _ in range(31)]
        m[0][0], m[1][0], m[0][1], m[2][2] = .20, .25, .25, .30
        q = reweight_draw_matrix(m, .4)
        total_over_1_5 = sum(p for h, row in enumerate(q)
                             for a, p in enumerate(row) if h + a > 1)
        total_under_1_5 = sum(p for h, row in enumerate(q)
                              for a, p in enumerate(row) if h + a < 2)
        home_positive_margin = sum(p for h, row in enumerate(q)
                                   for a, p in enumerate(row) if h > a)
        home_not_positive_margin = sum(p for h, row in enumerate(q)
                                       for a, p in enumerate(row) if h <= a)
        self.assertAlmostEqual(total_over_1_5 + total_under_1_5, 1)
        self.assertAlmostEqual(home_positive_margin + home_not_positive_margin, 1)
        self.assertGreater(total_over_1_5, .30)  # Higher draw mass at 2-2.

    def test_malformed_probabilities_shifts_or_matrices_fail_closed(self):
        p = {"H": .4, "D": .3, "A": .3}
        for bad in (float("nan"), float("inf"), True, 1.6, -1.6):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                reweight_draw_probabilities(p, bad)
        for bad in ({"H": .4, "D": .4}, {"H": .4, "D": .4, "A": .4},
                    {"H": True, "D": .3, "A": .7},
                    {"H": .4, "D": float("nan"), "A": .6}):
            with self.subTest(probabilities=bad), self.assertRaises(ValueError):
                reweight_draw_probabilities(bad, 0)
        with self.assertRaises(ValueError):
            reweight_draw_matrix([[1.0]], .4)


class DrawCalibrationTests(unittest.TestCase):
    def test_chronological_selection_is_reproducible_and_does_not_change_engine(self):
        rows = cases()
        original = copy.deepcopy(rows)
        output = run(rows)
        self.assertEqual(rows, original)
        self.assertEqual(output, run(list(reversed(rows))))
        self.assertEqual(output["fit_cases"], 80)
        self.assertEqual(output["evaluation_cases"], 100)
        self.assertGreater(output["selected_log_odds_shift"], 0)
        self.assertEqual(output["status"], "CHRONOLOGICAL_DRAW_RESEARCH_CHALLENGER_ONLY")
        self.assertFalse(output["weights_modified"])
        self.assertFalse(output["model_promoted"])
        self.assertFalse(output["production_ready"])
        self.assertFalse(output["betting_recommendations_authorized"])

    def test_evaluation_labels_cannot_train_draw_offset(self):
        rows = cases()
        first = run(rows)
        for r in rows:
            if r["date"] >= SPLIT:
                r["actual"] = "A"
        second = run(rows)
        for k in ("selected_log_odds_shift", "fit_sha256", "fit_trials"):
            self.assertEqual(first[k], second[k])
        self.assertNotEqual(first["evaluation_challenger"], second["evaluation_challenger"])

    def test_evaluation_forecasts_cannot_change_training(self):
        rows = cases()
        first = run(rows)
        for r in rows:
            if r["date"] >= SPLIT:
                r["model"] = {"H": .1, "D": .8, "A": .1}
        second = run(rows)
        self.assertEqual(first["selected_log_odds_shift"], second["selected_log_odds_shift"])
        self.assertEqual(first["fit_sha256"], second["fit_sha256"])

    def test_small_classes_and_unobserved_rows_fail_closed(self):
        checks = []
        rows = cases()
        checks.append(rows[:120])  # Only 40 evaluation cases.
        no_draws = cases()
        for r in no_draws:
            if r["date"] < SPLIT:
                r["actual"] = "H"
        checks.append(no_draws)
        outlier = cases()
        outlier[0]["date"] = "2024-12-31"
        checks.append(outlier)
        mixed = cases()
        mixed[1]["competition"] = "other"
        checks.append(mixed)
        duplicate = cases()
        duplicate[3]["match_id"] = duplicate[2]["match_id"]
        checks.append(duplicate)
        invalid = cases()
        invalid[3]["model"] = {"H": .4, "D": .4, "A": .4}
        checks.append(invalid)
        leakage = cases()
        leakage[3]["future_result"] = "H"
        checks.append(leakage)
        for index, rows in enumerate(checks):
            with self.subTest(index=index), self.assertRaises(ValueError):
                run(rows)

    def test_disjoint_calendar_and_invalid_date_blocked(self):
        rows = cases()
        with self.assertRaises(ValueError):
            evaluate_draw_challenger(rows, calibration_start="2025-03-22",
                                     evaluation_start="2025-03-22", evaluation_end=END)
        rows[0]["date"] = "2025-1-1"
        with self.assertRaises(ValueError):
            run(rows)

    def test_draw_count_and_probability_bias_not_mislabeled_as_live_accuracy(self):
        result = run(cases())
        baseline = result["evaluation_baseline"]
        challenger = result["evaluation_challenger"]
        self.assertEqual(baseline["actual_draw_count"], 40)
        self.assertEqual(baseline["cases"], 100)
        self.assertLess(baseline["mean_draw_probability"], baseline["actual_draw_fraction"])
        self.assertGreater(challenger["mean_draw_probability"], baseline["mean_draw_probability"])
        self.assertFalse(result["untouched_forward_holdout_verified"])
        self.assertTrue(result["score_totals_and_handicap_unvalidated"])


if __name__ == "__main__":
    unittest.main()
