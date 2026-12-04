"""Regression for verified Oct 23 freeze artifacts with 0.999999 1X2 mass.

Original frozen prediction.json bytes are NEVER normalized/rewritten; these
vectors are copied verbatim from run 39982369730's immutable research bundle
and its stored manifest SHA-256 identity was independently checked.
"""
import copy
from decimal import Decimal
import math
import unittest

from model import _round_1x2_unit_mass, score_matrix, from_score_matrix
from scripts.m100_unique_forward_cohort import (
    _score, _valid_frozen_probability_mass, evaluate_unique_forward_cohort,
)
from test_m100_unique_forward_cohort import (
    RID1, RID2, FIRST, SECOND, done, outcome_run, reg,
)

# Immutable 2026-10-23 research freeze run 39982369730:
# espn:eng.1:401878768, SHA-256(manifest)=7e191f69751cb44f20f0c798fc1259dc5ed258bb5fa12aa1b050f949b6689abb
# espn:fra.1:401876427, SHA-256(manifest)=3d35a318dae40552940a3a2ad83cdc69e26ffbf86e796148bfcf42a34332fa71
ARCHIVED = (
    {"H": 0.563496, "D": 0.214276, "A": 0.222227},
    {"H": 0.511075, "D": 0.223248, "A": 0.265676},
)


class ArchivedProbabilityRoundingTests(unittest.TestCase):
    def test_two_original_immutable_probability_triplets_are_valid(self):
        for original in ARCHIVED:
            with self.subTest(original=original):
                self.assertEqual(sum(Decimal(str(original[k]))
                                     for k in "HDA"), Decimal("0.999999"))
                self.assertTrue(_valid_frozen_probability_mass(original))

    def test_original_archived_bytes_remain_unchanged_when_scored(self):
        for idx, original in enumerate(ARCHIVED):
            with self.subTest(index=idx):
                mid = FIRST if idx == 0 else SECOND
                case = done(mid, goals=(2, 1), probabilities=copy.deepcopy(original))
                before = copy.deepcopy(case)
                scored = _score(case, mid)
                self.assertEqual(case, before)
                self.assertTrue(scored["correct"])
                self.assertTrue(math.isfinite(scored["log_loss"]))
                self.assertGreaterEqual(scored["brier"], 0)

    def test_two_microunit_shortfall_is_not_explained_by_six_digit_rounding(self):
        for value in ({"H": .563495, "D": .214276, "A": .222227},
                      {"H": .563498, "D": .214276, "A": .222228}):
            self.assertFalse(_valid_frozen_probability_mass(value))

    def test_zero_or_negative_or_nonfinite_and_missing_class_stay_invalid(self):
        bad = (
            {"H": 1.000002, "D": 0, "A": 0},
            {"H": -0.1, "D": 0.5, "A": 0.6},
            {"H": True, "D": .5, "A": .5},
            {"H": float("nan"), "D": .5, "A": .5},
            {"H": float("inf"), "D": .5, "A": .5},
            {"H": .5, "D": .5},
        )
        for v in bad:
            with self.subTest(v=v):
                self.assertFalse(_valid_frozen_probability_mass(v))

    def test_high_precision_data_keeps_original_stricter_mass_tolerance(self):
        self.assertFalse(_valid_frozen_probability_mass(
            {"H": 0.56349561, "D": 0.214276, "A": 0.222227}))
        self.assertTrue(_valid_frozen_probability_mass(
            {"H": 0.56349651, "D": 0.214276, "A": 0.222227}))

    def test_recomputed_scores_never_use_rescaled_original_predictions(self):
        original = ARCHIVED[0]
        case = done(FIRST, goals=(1, 1), probabilities=original)
        scored = _score(case, FIRST)
        expected_loss = -math.log(original["D"])
        expected_brier = sum((original[k] - (k == "D")) ** 2 for k in "HDA")
        self.assertAlmostEqual(scored["log_loss"], expected_loss, places=12)
        self.assertAlmostEqual(scored["brier"], expected_brier, places=12)

    def test_future_unit_mass_largest_remainder_fixes_one_micro_unit(self):
        p = {"H": 0.5634964, "D": 0.2142763, "A": 0.2222273}
        out = _round_1x2_unit_mass(p)
        self.assertEqual(sum(Decimal(str(out[k])) for k in "HDA"), Decimal(1))
        self.assertEqual(set(out), {"H", "D", "A"})
        self.assertTrue(all(abs(out[k] - p[k]) <= 1e-6 for k in "HDA"))

    def test_future_unit_mass_with_equal_remainders_is_deterministic(self):
        p = {"H": 0.3333335, "D": 0.3333335, "A": 0.333333}
        a = _round_1x2_unit_mass(p)
        b = _round_1x2_unit_mass(p)
        self.assertEqual(a, b)
        self.assertEqual(sum(Decimal(str(a[k])) for k in "HDA"), Decimal(1))

    def test_future_poisson_three_way_probabilities_always_sum_to_one(self):
        for home, away in ((0.0, 0.0), (0.8, 1.4), (2.015025, 1.194911),
                           (1.904134, 1.320440), (8.0, 0.1), (0.1, 8.0),
                           (7.5, 7.5)):
            with self.subTest(home=home, away=away):
                x = from_score_matrix(score_matrix(home, away, max_goals=30))
                p = x["probabilities"]
                self.assertEqual(sum(Decimal(str(p[k])) for k in "HDA"), Decimal(1))
                self.assertTrue(_valid_frozen_probability_mass(p))
                self.assertTrue(all(0 <= p[k] <= 1 for k in "HDA"))

    def test_synthetic_full_cohort_with_archived_six_digit_vectors_scores(self):
        rows = [done(FIRST, probabilities=ARCHIVED[0]),
                done(SECOND, probabilities=ARCHIVED[1], goals=(0, 2))]
        result = evaluate_unique_forward_cohort(
            reg(), {RID1: outcome_run(RID1, rows)},
            selected_run_ids=[RID1])
        self.assertEqual(result["internally_consistent_native_source_research_scores"], 2)
        self.assertTrue(result["all_distinct_fixtures_verified"])
        self.assertFalse(result["official_M100_accuracy_changed"])
        self.assertFalse(result["production_ready"])

    def test_forced_mass_gap_keeps_research_cohort_blocked(self):
        p = copy.deepcopy(ARCHIVED[0])
        p["H"] = 0.55
        rows = [done(FIRST, probabilities=p), done(SECOND)]
        result = evaluate_unique_forward_cohort(
            reg(), {RID1: outcome_run(RID1, rows)},
            selected_run_ids=[RID1])
        self.assertEqual(result["unresolved_distinct_fixtures"], 1)
        self.assertIsNone(result["descriptive_accuracy_only_if_all_distinct_complete"])


if __name__ == "__main__":
    unittest.main()
