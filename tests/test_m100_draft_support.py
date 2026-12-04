"""Mathematical tests for draft score-matrix support and M100 no-call invariants."""
from __future__ import annotations

import copy
import unittest

from m100_draft_support import project_draft_support
from m100_engine import analyze
from test_m100_engine import envelope


def deterministic_score(h, a):
    matrix = [[0.0] * 31 for _ in range(31)]
    matrix[h][a] = 1.0
    return matrix


class DraftResearchSupportTests(unittest.TestCase):
    def test_no_betting_inputs_and_correct_joint_mass(self):
        draft = {"primary_1x2": "H",
                 "asian_handicap": {"side": "home", "line": -0.25},
                 "totals": {"side": "under", "line": 2.5},
                 "score_picks": ["1-0", "2-0"]}
        report = project_draft_support(deterministic_score(1, 0), draft)
        self.assertEqual(report["status"], "RESEARCH_SUPPORT_AUDITED")
        self.assertEqual(report["model_1x2_probabilities"], {"H": 1, "D": 0, "A": 0})
        self.assertEqual(report["selected_primary_1x2_mass"], 1)
        self.assertEqual(report["selected_joint_positive_mass"], 1)
        self.assertEqual(report["proposed_scores_total_mass"], 1)
        self.assertEqual(report["markets"]["asian_handicap"]["settlement_mass"]["WIN"], 1)
        self.assertEqual(report["markets"]["totals"]["settlement_mass"]["WIN"], 1)
        self.assertFalse(report["recommendation_authorized"])
        self.assertFalse(report["calibrated_support"])

    def test_two_market_half_wins_preserved(self):
        draft = {"primary_1x2": "D",
                 "asian_handicap": {"side": "away", "line": 0.25},
                 "totals": {"side": "over", "line": 1.75},
                 "score_picks": ["1-1"]}
        report = project_draft_support(deterministic_score(1, 1), draft)
        self.assertEqual(report["markets"]["asian_handicap"]["settlement_mass"]["HALF_WIN"], 1)
        self.assertEqual(report["markets"]["totals"]["settlement_mass"]["HALF_WIN"], 1)
        self.assertEqual(report["selected_joint_positive_mass"], 1)

    def test_logical_conflict_gets_zero_joint_mass_without_probability_edit(self):
        draft = {"primary_1x2": "A",
                 "asian_handicap": {"side": "home", "line": 0.5}}
        report = project_draft_support(deterministic_score(0, 1), draft)
        self.assertEqual(report["selected_primary_1x2_mass"], 1)
        self.assertEqual(report["selected_joint_positive_mass"], 0)
        self.assertIn("PRIMARY_1X2_AH_HARD_CONFLICT",
                      report["logical_consistency"]["flags"])

    def test_score_mass_does_not_double_count_repeated_scenarios(self):
        with self.assertRaisesRegex(ValueError, "duplicate score scenarios"):
            project_draft_support(deterministic_score(1, 0),
                                  {"primary_1x2": "H", "score_picks": ["1-0", "1-0"]})

    def test_matrix_shape_and_nonunit_mass_block(self):
        draft = {"primary_1x2": "H"}
        with self.assertRaises(ValueError):
            project_draft_support([[1.0]], draft)
        matrix = deterministic_score(1, 0)
        matrix[0][0] = 0.001
        with self.assertRaises(ValueError):
            project_draft_support(matrix, draft)

    def test_stored_model_output_is_not_modified(self):
        raw = envelope()
        base = analyze(raw)
        current = copy.deepcopy(raw)
        current["draft_selections"] = {
            "primary_1x2": "H",
            "asian_handicap": {"side": "home", "line": -0.25},
            "totals": {"side": "over", "line": 2.5},
            "score_picks": ["2-1"]}
        before = copy.deepcopy(current)
        after = analyze(current)
        self.assertEqual(current, before)
        self.assertEqual(base["research_forecast"], after["research_forecast"])
        self.assertEqual(base["market_comparison"], after["market_comparison"])
        self.assertEqual(base["goal_distribution_audit"], after["goal_distribution_audit"])
        report = after["draft_selection_audit"]["research_model_support"]
        self.assertEqual(report["status"], "RESEARCH_SUPPORT_AUDITED")
        self.assertEqual(report["market_odds_used"], False)
        self.assertFalse(after["production_ready"])
        self.assertEqual(after["direction"], "NO_CALL")

    def test_bad_draft_or_blocked_history_never_gets_support(self):
        data = envelope()
        data["draft_selections"] = {"primary_1x2": "H", "totals": {"side": "over", "line": 2.1}}
        bad = analyze(data)
        self.assertEqual(bad["draft_selection_audit"]["status"], "REJECT")
        self.assertNotEqual(bad["draft_selection_audit"]["research_model_support"]["status"],
                            "RESEARCH_SUPPORT_AUDITED")
        data = envelope()
        data["history"] = []
        data["draft_selections"] = {"primary_1x2": "H"}
        blocked = analyze(data)
        self.assertEqual(blocked["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertEqual(blocked["draft_selection_audit"]["research_model_support"]["status"],
                         "NOT_AVAILABLE_FORECAST_BLOCKED_OR_DRAFT_INVALID")


if __name__ == "__main__":
    unittest.main()
