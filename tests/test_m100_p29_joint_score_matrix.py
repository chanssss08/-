"""P2.9 one-matrix multi-market mathematical and source-integrity tests.

Use synthetic fixture labels; no original archive/Python/Windows acceptance is
claimed by this test file merely being added to the repository.
"""
from __future__ import annotations

import copy
import math
import unittest

from model import score_matrix, from_score_matrix
from m100_score_dependence import validate_matrix
from m100_handicap_proper_scores import grade_handicap_settlements
from m100_paired_block_uncertainty import METRICS
from scripts.m100_p23_reliability_tail_audit import CANDIDATES, GOAL_BUCKETS
from scripts.m100_p28_shadow_calibration import audit_shadow_calibration
from scripts.m100_p29_joint_score_matrix import (
    _matrix_marginals, _score_joint_matrix, tilt_score_matrix,
    audit_joint_score_matrices, _case_hash,
)
from test_m100_p25_temporal_challenger_gate import sample_rows

MEANS = {
    "baseline": (1.65, 1.18),
    "goals_only": (1.38, 1.28),
    "goals_xg_blend_50": (1.515, 1.23),
}


def compatible_cases():
    """Synthetic P2.5 full 500 fixtures, all joint markets from one matrix."""
    rows = sample_rows()
    rate_rows, graded_rows = [], []
    for row in rows:
        rate = {"match_id": row["match_id"], "date": row["date"],
                "competition": row["competition"], "per_variant": {}}
        score = {"match_id": row["match_id"], "date": row["date"],
                 "per_variant": {}}
        for candidate in CANDIDATES:
            home_mean, away_mean = MEANS[candidate]
            matrix = score_matrix(home_mean, away_mean, max_goals=30)
            marg = _matrix_marginals(matrix)
            one = from_score_matrix(matrix)["probabilities"]
            row["per_variant"][candidate] = {
                "1x2": one, "goal_buckets": marg["goal_buckets"],
                "events": marg["events"],
            }
            rate["per_variant"][candidate] = {
                "home_mean": home_mean, "away_mean": away_mean}
            outcome = row["actual_goals"]
            grades, _, _ = _score_joint_matrix(
                matrix, outcome["home"], outcome["away"])
            score["per_variant"][candidate] = dict(grades)
        rate_rows.append(rate)
        graded_rows.append(score)
    return rows, rate_rows, graded_rows


class P29JointMatrixMathTests(unittest.TestCase):
    def setUp(self):
        self.matrix = score_matrix(1.65, 1.18, max_goals=30)

    def test_zero_frozen_offset_preserves_all_matrix_cells(self):
        original = copy.deepcopy(self.matrix)
        adjusted = tilt_score_matrix(
            self.matrix, {"H": 0.0, "D": 0.0, "A": 0.0})
        self.assertEqual(original, self.matrix)
        self.assertLess(max(abs(adjusted[h][a] - original[h][a])
                            for h in range(31) for a in range(31)), 1e-15)

    def test_nonzero_draw_tilt_changes_1x2_and_all_markets_consistently(self):
        prior = _matrix_marginals(self.matrix)
        adjusted = tilt_score_matrix(
            self.matrix, {"H": -0.1, "D": 0.3, "A": 0.0})
        after = _matrix_marginals(adjusted)
        self.assertGreater(after["1x2"]["D"], prior["1x2"]["D"])
        self.assertLess(after["1x2"]["H"], prior["1x2"]["H"])
        self.assertAlmostEqual(sum(after["1x2"].values()), 1, places=12)
        self.assertAlmostEqual(sum(after["goal_buckets"].values()), 1, places=12)
        self.assertGreater(abs(after["events"]["over_2_5"] -
                               prior["events"]["over_2_5"]), 0.00001)
        self.assertGreater(abs(after["events"]["btts_yes"] -
                               prior["events"]["btts_yes"]), 0.00001)
        self.assertNotEqual(
            grade_handicap_settlements(self.matrix, 1, 1),
            grade_handicap_settlements(adjusted, 1, 1))
        validate_matrix(adjusted)

    def test_same_relative_distribution_within_each_h_d_a_outcome(self):
        shifted = tilt_score_matrix(
            self.matrix, {"H": -0.3, "D": 0.2, "A": 0.0})
        original = _matrix_marginals(self.matrix)["1x2"]
        updated = _matrix_marginals(shifted)["1x2"]
        for h, a in ((0, 0), (1, 1), (1, 0), (2, 1), (0, 1), (1, 2)):
            outcome = "H" if h > a else "D" if h == a else "A"
            self.assertAlmostEqual(
                self.matrix[h][a] / original[outcome],
                shifted[h][a] / updated[outcome], places=12)

    def test_home_asian_plus_one_is_not_away_plus_one(self):
        home = grade_handicap_settlements(self.matrix, 0, 1)
        self.assertEqual(set(home), {
            "asian_home_minus_1_brier", "asian_home_minus_0_25_brier",
            "asian_home_plus_0_25_brier", "asian_home_plus_1_brier"})
        self.assertTrue(all(0 <= value <= 2 for value in home.values()))
        self.assertNotEqual(home["asian_home_minus_1_brier"],
                            home["asian_home_plus_1_brier"])

    def test_original_and_shadow_score_fields_have_identical_structure(self):
        a, _, prior = _score_joint_matrix(self.matrix, 1, 1)
        b, _, later = _score_joint_matrix(
            tilt_score_matrix(self.matrix, {"H": -.2, "D": .3, "A": 0.}),
            1, 1)
        self.assertEqual(set(a), set(METRICS))
        self.assertEqual(set(b), set(METRICS))
        self.assertTrue(0 <= prior["events"]["total_6plus"] <= 1)
        self.assertTrue(0 <= later["events"]["total_6plus"] <= 1)
        self.assertTrue(all(math.isfinite(v) for v in a.values()))

    def test_invalid_score_grid_rejected(self):
        with self.assertRaisesRegex(ValueError, "shape"):
            tilt_score_matrix([[1.]], {"H": .1, "D": 0., "A": 0.})

    def test_negative_or_nan_matrix_weight_rejected(self):
        for value in (-.01, math.nan):
            with self.subTest(value=value):
                m = copy.deepcopy(self.matrix)
                m[0][0] = value
                with self.assertRaises(ValueError):
                    tilt_score_matrix(m, {"H": 0., "D": 0., "A": 0.})

    def test_offsets_cannot_escape_fixed_p28_bound_or_away_anchor(self):
        for offset in (
                {"H": 10., "D": 0., "A": 0.},
                {"H": 0., "D": 0., "A": .01},
                {"H": math.nan, "D": 0., "A": 0.}):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                tilt_score_matrix(self.matrix, offset)


class P29CohortJointMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.rates, cls.scores = compatible_cases()
        cls.p28 = audit_shadow_calibration(cls.rows)

    def test_full_synthetic_three_candidate_score_reconciliation(self):
        rows = copy.deepcopy(self.rows)
        rates = copy.deepcopy(self.rates)
        scores = copy.deepcopy(self.scores)
        report = audit_joint_score_matrices(
            rows, rates, scores, p28_report=copy.deepcopy(self.p28))
        self.assertEqual(report["fixtures"], 500)
        self.assertEqual(report["source_p28_original_case_sha256"], _case_hash(rows))
        self.assertEqual(set(report["candidate_results"]), set(CANDIDATES))
        self.assertTrue(report[
            "source_1x2_goal_bucket_btts_and_asian_derived_from_same_matrix"])
        for model in CANDIDATES:
            cards = report["candidate_results"][model]["by_period"]
            self.assertEqual(sum(v["fixtures"] for v in cards.values()), 500)
            for period in cards:
                value = cards[period]
                self.assertEqual(set(value["by_league"]),
                                 set(row["competition"] for row in rows))
                self.assertEqual(value["paired_calendar_day_uncertainty"][
                    "bootstrap_replicates"], 400)
                self.assertEqual(set(value["markets"]["original"]),
                                 set(METRICS) | {"total_6plus_brier"})
        self.assertFalse(report["production_ready"])
        self.assertEqual(report["selection_recommendation"], "NO_CALL")
        self.assertEqual(rows, self.rows)
        self.assertEqual(rates, self.rates)
        self.assertEqual(scores, self.scores)

    def test_one_original_1x2_conflict_blocks_join(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["per_variant"]["baseline"]["1x2"]["H"] += .02
        with self.assertRaisesRegex(ValueError, "source_original_1x2"):
            audit_joint_score_matrices(
                rows, self.rates, self.scores, p28_report=self.p28)

    def test_one_original_goals_bucket_conflict_blocks_join(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["per_variant"]["baseline"]["goal_buckets"]["8+"] += .0002
        with self.assertRaisesRegex(ValueError, "source_goal_bucket"):
            audit_joint_score_matrices(
                rows, self.rates, self.scores, p28_report=self.p28)

    def test_original_scoreline_and_asian_case_scores_must_match(self):
        scores = copy.deepcopy(self.scores)
        scores[0]["per_variant"]["baseline"][
            "asian_home_minus_0_25_brier"] += .02
        with self.assertRaisesRegex(ValueError, "original_p22_same_case_market_score_drift"):
            audit_joint_score_matrices(
                self.rows, self.rates, scores, p28_report=self.p28)

    def test_corrupt_prior_means_or_fixture_order_blocks_join(self):
        rates = copy.deepcopy(self.rates)
        rates[0]["per_variant"]["goals_only"]["home_mean"] = -1.
        with self.assertRaisesRegex(ValueError, "invalid_pre_match_goal_mean"):
            audit_joint_score_matrices(
                self.rows, rates, self.scores, p28_report=self.p28)

    def test_wrong_fixture_checksum_blocks_join(self):
        fake = copy.deepcopy(self.p28)
        fake["same_fixture_ids_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "same_fixture_source_bound"):
            audit_joint_score_matrices(
                self.rows, self.rates, self.scores, p28_report=fake)


if __name__ == "__main__":
    unittest.main()
