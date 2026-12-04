"""Opt-in M100 xG challenger: no silent production parameter changes."""
import copy
import unittest

from historical_model import forecast_history
from m100_engine import analyze
from test_historical_model import TARGET, ASOF, CONFIG, history
from test_m100_engine import envelope


class HistoricalCandidateIntegrationTests(unittest.TestCase):
    def estimate(self, rows=None, **override):
        conf={**CONFIG, **override}
        return forecast_history(TARGET,history() if rows is None else rows,
                                analysis_at_utc=ASOF,config=conf)

    def test_time_decay_pooled_candidate_works_only_when_opted_in(self):
        rows=history()
        rows[0]["home_xg"]=3
        rows[2]["away_xg"]=0.2
        before=copy.deepcopy(rows)
        unchanged=self.estimate(rows)
        candidate=self.estimate(rows,research_variant="time_decay_pooled")
        self.assertEqual(unchanged["status"],"RESEARCH_FORECAST")
        self.assertEqual(unchanged["research_variant"],"baseline")
        self.assertEqual(candidate["status"],"RESEARCH_FORECAST")
        self.assertEqual(candidate["research_variant"],"time_decay_pooled")
        self.assertTrue(candidate["candidate_historical_benchmark_not_live_proof"])
        self.assertNotEqual(unchanged["input_snapshot_sha256"],candidate["input_snapshot_sha256"])
        self.assertNotEqual(unchanged["probabilities"],candidate["probabilities"])
        self.assertFalse(candidate["market_inputs_used"])
        self.assertFalse(candidate["lineup_adjustment_applied"])
        self.assertFalse(candidate["production_ready"])
        self.assertEqual(rows,before)

    def test_pooled_candidate_opt_in_uses_undecayed_joint_attack_defence(self):
        rows = history()
        rows[0]["home_xg"] = 3.0
        baseline = self.estimate(rows)
        pooled = self.estimate(rows, research_variant="pooled")
        decay = self.estimate(rows, research_variant="time_decay_pooled")
        self.assertEqual(pooled["status"], "RESEARCH_FORECAST")
        self.assertEqual(pooled["research_variant"], "pooled")
        self.assertNotEqual(baseline["input_snapshot_sha256"], pooled["input_snapshot_sha256"])
        self.assertNotEqual(pooled["input_snapshot_sha256"], decay["input_snapshot_sha256"])
        self.assertFalse(pooled["production_ready"])
        self.assertFalse(pooled["market_inputs_used"])

    def test_reject_unapproved_candidate(self):
        for variant in ("opponent_adjusted","auto","",None,123,False):
            with self.subTest(variant=variant):
                report=self.estimate(research_variant=variant)
                self.assertEqual(report["status"],"BLOCKED_HISTORY_FORECAST")
                self.assertIsNone(report["probabilities"])

    def test_missing_history_blocked_no_emergency_backfill(self):
        report=self.estimate(history()[:2], research_variant="time_decay_pooled")
        self.assertEqual(report["status"],"BLOCKED_HISTORY_FORECAST")
        self.assertIsNone(report["probabilities"])

    def test_ineligible_future_history_does_not_change_candidate(self):
        rows=history()
        baseline=self.estimate(rows,research_variant="time_decay_pooled")
        rows.append({**rows[0], "match_id":"future", "date":"2026-10-22",
                     "home_xg":8,"available_at_utc":"2026-10-22T23:00:00Z"})
        replay=self.estimate(rows,research_variant="time_decay_pooled")
        self.assertEqual(baseline["input_snapshot_sha256"],replay["input_snapshot_sha256"])
        self.assertEqual(baseline["probabilities"],replay["probabilities"])

    def test_model_output_remains_no_call_and_betting_separated(self):
        data=envelope()
        unchanged=analyze(data)
        data["history_config"]={**CONFIG, "research_variant":"time_decay_pooled"}
        alt=analyze(data)
        self.assertEqual(alt["status"],"RESEARCH_ANALYZED")
        self.assertEqual(alt["research_forecast"]["research_variant"],"time_decay_pooled")
        self.assertFalse(alt["production_ready"])
        self.assertEqual(alt["direction"],"NO_CALL")
        self.assertFalse(alt["market_comparison"]["probability_blending_applied"])
        self.assertFalse(alt["prediction_confidence_audit"]["success_rate_certified"])
        self.assertEqual(unchanged["research_forecast"]["research_variant"],"baseline")

    def test_default_computation_preserved_when_config_explicit_baseline(self):
        original=self.estimate()
        explicit=self.estimate(research_variant="baseline")
        self.assertEqual(original["probabilities"],explicit["probabilities"])
        self.assertEqual(original["input_snapshot_sha256"],explicit["input_snapshot_sha256"])


if __name__=="__main__":
    unittest.main()
