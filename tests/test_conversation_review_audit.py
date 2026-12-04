"""Regression tests for review scoring; never use outcomes as features."""
import copy
import unittest

from scripts.audit_conversation_reviews import (
    audit_review, audit_selection_consistency, settle,
)


def fixture(**changes):
    base = {
        "id": "001", "match_date_local": "2026-11-03/04", "home": "Home",
        "away": "Away", "score": [2, 0], "pick": "H", "fallback": ["D"],
        "total": {"side": "under", "line": 2.75},
        "ah": {"side": "home", "line": -1.25},
        "score_picks": ["2-0", "1-0"], "actual_1x2": "H",
    }
    base.update(changes)
    return base


class SettlementTests(unittest.TestCase):
    def test_full_and_quarter_settlement(self):
        self.assertEqual(settle("asian_handicap", "home", -1.25, 2, 0), "WIN")
        self.assertEqual(settle("asian_handicap", "home", -1.25, 1, 0), "HALF_LOSS")
        self.assertEqual(settle("asian_handicap", "home", -0.25, 1, 1), "HALF_LOSS")
        self.assertEqual(settle("asian_handicap", "away", 0.25, 1, 1), "HALF_WIN")
        self.assertEqual(settle("asian_handicap", "home", -1, 1, 0), "PUSH")
        self.assertEqual(settle("totals", "over", 2.75, 2, 1), "HALF_WIN")
        self.assertEqual(settle("totals", "under", 2.75, 2, 1), "HALF_LOSS")
        self.assertEqual(settle("totals", "over", 3, 2, 1), "PUSH")
        self.assertEqual(settle("totals", "under", 2.5, 1, 1), "WIN")

    def test_invalid_inputs_are_not_silently_rounded(self):
        for line in (2.1, float("nan"), True, 25):
            with self.subTest(line=line):
                with self.assertRaises(ValueError):
                    settle("totals", "over", line, 1, 1)
        with self.assertRaises(ValueError):
            settle("asian_handicap", "home", -0.5, True, 1)

    def test_direction_vs_handicap_hard_conflict(self):
        result = audit_selection_consistency(
            "A", {"side": "home", "line": 0.5}, None, ["1-2"])
        self.assertIn("PRIMARY_1X2_AH_HARD_CONFLICT", result["flags"])

    def test_legitimate_opposite_handicap_hedge_is_possible(self):
        result = audit_selection_consistency(
            "H", {"side": "away", "line": 1.5}, None, ["1-0"])
        self.assertNotIn("PRIMARY_1X2_AH_HARD_CONFLICT", result["flags"])

    def test_score_scenarios_are_flags_not_weight_adjustments(self):
        result = audit_selection_consistency(
            "H", None, {"side": "over", "line": 3.5}, ["1-1", "2-0"])
        self.assertEqual(result["flags"], [
            "FIRST_SCORE_CONFLICTS_PRIMARY", "NO_SCORE_SUPPORTS_TOTAL"])

    def test_primary_win_with_first_draw_score_is_audited(self):
        inconsistent = audit_selection_consistency(
            "H", None, None, ["1-1", "2-1"])
        self.assertEqual(inconsistent["status"], "CONFLICT")
        self.assertIn("FIRST_SCORE_CONFLICTS_PRIMARY", inconsistent["flags"])
        compatible = audit_selection_consistency("H", None, None, ["2-1", "1-1"])
        self.assertEqual(compatible["status"], "CHECKED")

    def test_ah_total_impossibility(self):
        result = audit_selection_consistency(
            "H", {"side": "home", "line": -2.5},
            {"side": "under", "line": 1.5}, ["3-0"])
        self.assertIn("AH_TOTAL_HARD_CONFLICT", result["flags"])


class ReviewTests(unittest.TestCase):
    def test_recomputes_metrics_without_promotion(self):
        data = {"fixtures": [
            fixture(),
            fixture(id="002", score=[1, 1], pick="D", actual_1x2="D",
                    total={"side": "over", "line": 2.25},
                    ah={"side": "away", "line": 0.25}, score_picks=["1-1"]),
        ]}
        result = audit_review(data)
        self.assertEqual(result["status"], "REVIEW_AUDITED")
        self.assertEqual(result["metrics"]["primary_1x2_hits"], 2)
        self.assertEqual(result["metrics"]["asian_hits"], 2)
        self.assertEqual(result["fixtures"][1]["asian_grade"], "HALF_WIN")
        self.assertEqual(result["fixtures"][1]["totals_grade"], "HALF_LOSS")
        self.assertFalse(result["weight_changes_applied"])
        self.assertEqual(result["model_validation_status"], "NOT_VALIDATED")

    def test_first_score_conflict_count_is_not_lost_in_backup_score(self):
        source = fixture(score_picks=["1-1", "2-0"])
        result = audit_review({"fixtures": [source]})
        self.assertEqual(result["metrics"]["first_score_direction_conflicts"], 1)
        self.assertEqual(result["metrics"]["score_scenario_mismatches"], 1)
        self.assertEqual(result["metrics"]["primary_1x2_hits"], 1)
        with self.assertRaisesRegex(ValueError, "stale aggregate"):
            audit_review({"fixtures": [source], "metrics": {"first_score_direction_conflicts": 0}})

    def test_duplicate_fixtures_and_stale_metrics_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit_review({"fixtures": [fixture(), fixture()]})
        with self.assertRaisesRegex(ValueError, "stale aggregate"):
            audit_review({"fixtures": [fixture()], "metrics": {"matches": 2}})

    def test_stale_stored_outcome_and_grade_rejected(self):
        with self.assertRaisesRegex(ValueError, "stored actual"):
            audit_review({"fixtures": [fixture(actual_1x2="A")]})
        with self.assertRaisesRegex(ValueError, "stale stored field"):
            audit_review({"fixtures": [fixture(totals_grade="LOSS")]})

    def test_input_unchanged(self):
        record = {"fixtures": [fixture()]}
        before = copy.deepcopy(record)
        audit_review(record)
        self.assertEqual(record, before)


if __name__ == "__main__":
    unittest.main()
