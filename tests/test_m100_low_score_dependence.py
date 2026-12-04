"""M100 opt-in low-score correlation: all markets must share the same matrix."""
import math
import unittest

from historical_model import forecast_history
from m100_score_dependence import (
    research_score_matrix, validate_matrix, RHO, VARIANT)
from m100_goal_distribution import audit_goal_distribution
from m100_research_line_projection import market_free_line_projection
from m100_engine import analyze
from model import from_score_matrix
from test_historical_model import TARGET, ASOF, CONFIG, history
from test_m100_engine import envelope


class CorrelatedScoreResearchTests(unittest.TestCase):
    def test_fixed_strength_and_mass(self):
        self.assertEqual(RHO, -0.12)
        for h, a in ((0, 0), (1.5, 1.1), (2, 0.1), (8, 8)):
            with self.subTest(means=(h, a)):
                matrix = research_score_matrix(h, a, variant=VARIANT)
                self.assertIs(validate_matrix(matrix), matrix)
                self.assertAlmostEqual(sum(map(sum, matrix)), 1.0, places=10)
                self.assertTrue(all(p >= 0 for row in matrix for p in row))

    def test_higher_low_score_draws_without_changing_goal_4plus_tail(self):
        h, a = 1.5, 1.1
        base = research_score_matrix(h, a)
        correlated = research_score_matrix(h, a, variant=VARIANT)
        self.assertGreater(correlated[0][0], base[0][0])
        self.assertGreater(correlated[1][1], base[1][1])
        self.assertLess(correlated[0][1], base[0][1])
        self.assertLess(correlated[1][0], base[1][0])
        self.assertGreater(from_score_matrix(correlated)["probabilities"]["D"],
                           from_score_matrix(base)["probabilities"]["D"])
        self.assertAlmostEqual(
            sum(p for hi,row in enumerate(correlated) for ai,p in enumerate(row) if hi+ai >= 4),
            sum(p for hi,row in enumerate(base) for ai,p in enumerate(row) if hi+ai >= 4),
            delta=1e-11)
        for hi in range(31):
            self.assertAlmostEqual(sum(base[hi]), sum(correlated[hi]), delta=1e-11)
        for ai in range(31):
            self.assertAlmostEqual(sum(row[ai] for row in base),
                                   sum(row[ai] for row in correlated), delta=1e-11)

    def test_matrix_validator_rejects_forged_invalid_inputs(self):
        valid = research_score_matrix(1.2,1.1,variant=VARIANT)
        for v in (None, [], [[1.0]], [[0]*31]*31):
            with self.subTest(v=str(v)[:50]), self.assertRaises(ValueError):
                validate_matrix(v)
        broken = [r.copy() for r in valid]
        broken[0][0] = -1
        with self.assertRaises(ValueError):
            validate_matrix(broken)
        broken = [r.copy() for r in valid]
        broken[0][0] = float("nan")
        with self.assertRaises(ValueError):
            validate_matrix(broken)
        broken = [r.copy() for r in valid]
        broken[0][0] += 0.02
        with self.assertRaises(ValueError):
            validate_matrix(broken)

    def test_frozen_baseline_not_changed_by_opt_in(self):
        cfg = {**CONFIG, "research_variant":"time_decay_pooled"}
        unchanged = forecast_history(TARGET, history(), analysis_at_utc=ASOF, config=cfg)
        candidate = forecast_history(TARGET, history(), analysis_at_utc=ASOF,
            config={**cfg, "research_variant":VARIANT})
        self.assertEqual(unchanged["status"],"RESEARCH_FORECAST")
        self.assertEqual(candidate["status"],"RESEARCH_FORECAST")
        self.assertEqual(unchanged["goal_forecast"],candidate["goal_forecast"])
        self.assertNotEqual(unchanged["probabilities"],candidate["probabilities"])
        self.assertNotEqual(unchanged["input_snapshot_sha256"],
                            candidate["input_snapshot_sha256"])
        self.assertEqual(candidate["low_score_dependence"]["rho"],RHO)
        self.assertEqual(candidate["direction"],max(candidate["probabilities"],
                                                    key=candidate["probabilities"].get))
        self.assertFalse(candidate["production_ready"])
        self.assertFalse(candidate["lineup_adjustment_applied"])
        self.assertEqual(unchanged["probabilities"],
                         forecast_history(TARGET,history(),analysis_at_utc=ASOF,
                                          config=cfg)["probabilities"])

    def test_full_engine_uses_same_matrix_for_all_markets(self):
        data=envelope()
        data["history_config"] = {**CONFIG, "research_variant":VARIANT}
        result=analyze(data)
        self.assertEqual(result["status"],"RESEARCH_ANALYZED")
        self.assertEqual(result["direction"],"NO_CALL")
        self.assertFalse(result["production_ready"])
        means=result["research_forecast"]["goal_forecast"]
        matrix=research_score_matrix(means["home"],means["away"],variant=VARIANT)
        self.assertEqual(from_score_matrix(matrix)["probabilities"],
                         result["research_forecast"]["probabilities"])
        totals=result["goal_distribution_audit"]
        self.assertEqual(totals["status"],"UNCALIBRATED_RESEARCH_LOW_SCORE_DEPENDENCE")
        both=sum(p for hi,r in enumerate(matrix) for ai,p in enumerate(r)
                 if hi>0 and ai>0)
        self.assertAlmostEqual(totals["both_teams_to_score"],both,places=8)
        self.assertEqual(result["odds_free_line_projection"]["status"],
                         "UNCALIBRATED_CORRELATED_ODDS_FREE_LINE_PROJECTIONS")
        expected=market_free_line_projection(
            means["home"], means["away"], matrix_override=matrix)
        self.assertEqual(result["odds_free_line_projection"]["totals"],expected["totals"])
        self.assertEqual(result["odds_free_line_projection"]["asian_handicap_home_line"],
                         expected["asian_handicap_home_line"])
        self.assertEqual(result["forecast_robustness_audit"]["research_variant"],VARIANT)
        self.assertTrue(result["forecast_robustness_audit"]["low_score_dependency_applied"])
        self.assertTrue(result["forecast_robustness_audit"]["time_decay_applied"])

    def test_no_fixture_on_insufficient_history_or_evidence(self):
        bad=forecast_history(TARGET,history()[:1],analysis_at_utc=ASOF,
            config={**CONFIG, "research_variant":VARIANT})
        self.assertEqual(bad["status"],"BLOCKED_HISTORY_FORECAST")
        self.assertIsNone(bad["probabilities"])
        env=envelope()
        env["history_config"]={**CONFIG,"research_variant":VARIANT}
        env["history"]=[]
        out=analyze(env)
        self.assertEqual(out["direction"],"NO_CALL")
        self.assertEqual(out["odds_free_line_projection"]["status"],
                         "NOT_AVAILABLE_RESEARCH_BLOCKED")


if __name__ == "__main__":
    unittest.main()
