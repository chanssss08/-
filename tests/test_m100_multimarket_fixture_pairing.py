"""Identity-bound score audit: equal counts do not imply paired fixtures."""
import copy
import unittest

from model import score_matrix
from m100_multimarket_score_audit import (
    grade_score_matrix, summarize_score_grades, compare_multimarket_scorecards)


def cohort(ids, matrix=None):
    m = matrix or score_matrix(1.3, 1.1, max_goals=30)
    return [
        {"date": day, "match_id": mid, "multimarket": {
            "baseline": grade_score_matrix(m, i % 3, (i + 1) % 2),
            "candidate": grade_score_matrix(m, i % 3, (i + 1) % 2)
        }} for i, (day, mid) in enumerate(ids)
    ]


class SameFixtureMultiMarketTests(unittest.TestCase):
    def test_reordered_same_cases_keep_identity_hash(self):
        ids = [("2026-01-03", "a"), ("2026-01-04", "b"),
               ("2026-01-05", "c")]
        a = cohort(ids)
        b = cohort(ids)
        b.reverse()
        ref = summarize_score_grades(a, "baseline")
        cand = summarize_score_grades(b, "candidate")
        self.assertEqual(ref["fixture_identity_sha256"],
                         cand["fixture_identity_sha256"])
        out = compare_multimarket_scorecards(
            {"baseline": ref, "candidate": cand}, "baseline")
        self.assertTrue(out["candidate"]["fixture_identity_matched"])
        self.assertFalse(out["candidate"]["production_promotion_authorized"])

    def test_same_match_count_but_different_fixture_ids_cannot_pass(self):
        ids = [("2026-01-03", "a"), ("2026-01-04", "b")]
        a = summarize_score_grades(cohort(ids), "baseline")
        b = summarize_score_grades(cohort([
            ("2026-01-03", "a"), ("2026-01-04", "replaced")]), "candidate")
        self.assertEqual(a["matches"], b["matches"])
        with self.assertRaisesRegex(ValueError, "different_fixture_identities"):
            compare_multimarket_scorecards({"baseline": a, "candidate": b},
                                           "baseline")

    def test_repeated_fixture_identity_rejected(self):
        rows = cohort([("2026-01-03", "a"), ("2026-01-03", "a")])
        with self.assertRaisesRegex(ValueError, "duplicate_fixture"):
            summarize_score_grades(rows, "candidate")

    def test_incomplete_identity_rejected(self):
        rows = cohort([("2026-01-03", "a"), ("2026-01-04", "b")])
        del rows[0]["date"]
        with self.assertRaisesRegex(ValueError, "partial_fixture_identity"):
            summarize_score_grades(rows, "candidate")

    def test_no_identity_must_not_be_labeled_broad_improvement(self):
        a = {"matches": 2, "scoreline_log_loss": 3.0,
             "over_2_5_brier": .2, "over_3_5_brier": .2,
             "btts_brier": .2}
        b = {**a, "scoreline_log_loss": 2.8, "over_2_5_brier": .1,
             "over_3_5_brier": .1, "btts_brier": .1}
        out = compare_multimarket_scorecards({"baseline": a, "candidate": b},
                                             "baseline")
        self.assertFalse(out["candidate"]["fixture_identity_matched"])
        self.assertFalse(out["candidate"]["research_broad_multimarket_improvement"])
        self.assertTrue(out["candidate"]["improved_proper_scores"])

    def test_identity_mismatch_with_missing_side_is_not_assumed_equal(self):
        ids = [("2026-01-03", "a"), ("2026-01-04", "b")]
        a = summarize_score_grades(cohort(ids), "baseline")
        b = dict(a)
        del b["fixture_identity_sha256"]
        with self.assertRaisesRegex(ValueError, "different_fixture_identities"):
            compare_multimarket_scorecards({"baseline": a, "candidate": b},
                                           "baseline")

    def test_no_mutation_of_grading_inputs(self):
        rows = cohort([("2026-01-03", "a"), ("2026-01-04", "b")])
        original = copy.deepcopy(rows)
        summarize_score_grades(rows, "baseline")
        self.assertEqual(rows, original)


if __name__ == "__main__":
    unittest.main()
