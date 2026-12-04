"""Synthetic P3.8 tests: these do not substitute for the real source archive."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.m100_p38_historical_score_decision import (
    CANDIDATES, EVENTS, PERIODS, LEAGUES, SOURCE_STATUS,
    audit_existing_v8, main, git_blob_sha,
)

LEAGUE_COUNTS = (798, 793, 625, 792, 649)


def group(n):
    events = {}
    for event in EVENTS:
        mean = {"over_2_5": .5, "btts_yes": .4, "total_4plus": .3,
                "total_5plus": .2, "total_6plus": .1, "total_8plus": .05}[event]
        events[event] = {
            "n": n, "actual_positives": 0, "actual_rate": 0.,
            "mean_prediction": mean, "prediction_minus_actual_pp": mean * 100,
            "brier": .25, "rare_fewer_than_50_positives": True,
        }
    models = {model: {
        "accuracy": .5, "one_x_two_brier": .6, "one_x_two_logloss": 1.,
        "events": copy.deepcopy(events),
    } for model in CANDIDATES}
    return {"n": n, "by_model": models}


def payload():
    return {
        "status": SOURCE_STATUS, "original_understat_jsonl_rows": 14635,
        "matched_past_fixtures": 3657, "original_fixtures": 3854, "excluded": 197,
        "candidate_models": list(CANDIDATES), "analyzed_events": list(EVENTS),
        "facts_from_previous_executed_v8_replay_not_new_python_run": True,
        "original_45_gzip_bodies_revalidated_by_this_stage": False,
        "original_3657_case_python_run_executed_by_this_stage": False,
        "historical_xg_available_before_original_kickoff_proven": False,
        "no_same_case_new_model_weights_learned": True,
        "no_automatic_correction_factor_or_betting_conclusions": True,
        "production_ready": False, "selection_recommendation": "NO_CALL",
        "pooled": group(3657),
        "by_period": {k: group(n) for k, n in PERIODS.items()},
        "by_league": {k: group(n) for k, n in zip(LEAGUES, LEAGUE_COUNTS)},
    }


def consistent_payload():
    """Synthetic distributions reconcile by labels and means; temporal bias flips."""
    o = payload()
    period_rates = {"2024_25": .60, "2025_26": .60, "2026_27_partial": .30}
    pooled_rate = sum(PERIODS[p] * period_rates[p] for p in PERIODS) / 3657

    def update(group, model, rate, n_override=None):
        n = group["n"]
        positives = n // 2 if n_override is None else n_override
        for e in EVENTS:
            item = group["by_model"][model]["events"][e]
            item["actual_positives"] = positives
            item["actual_rate"] = round(positives / n, 8)
            item["rare_fewer_than_50_positives"] = positives < 50
            forecast = (rate if e == "over_2_5" else
                        {"btts_yes": .30, "total_4plus": .20, "total_5plus": .15,
                         "total_6plus": .10, "total_8plus": .05}[e])
            item["mean_prediction"] = round(forecast, 8)
            item["prediction_minus_actual_pp"] = round(100 * (item["mean_prediction"] - positives / n), 4)

    for model in CANDIDATES:
        for p, card in o["by_period"].items():
            update(card, model, period_rates[p] if model == "baseline" else .52)
        for card in o["by_league"].values():
            update(card, model, pooled_rate if model == "baseline" else .52)
        update(o["pooled"], model, pooled_rate if model == "baseline" else .52, 1827)
    return o


class P38HistoricalReauditTests(unittest.TestCase):
    def test_synthetic_source_cohort_integrity(self):
        got = audit_existing_v8(consistent_payload())
        self.assertEqual(got["matched_past_fixtures"], 3657)
        self.assertFalse(got["production_ready"])

    def test_forged_source_replay_flag_blocked(self):
        p = consistent_payload()
        p["original_3657_case_python_run_executed_by_this_stage"] = True
        with self.assertRaisesRegex(ValueError, "p38_source_replay_or_production_claim_inconsistent"):
            audit_existing_v8(p)

    def test_period_event_brier_tamper_blocked(self):
        p = consistent_payload()
        p["by_period"]["2024_25"]["by_model"]["baseline"]["events"]["over_2_5"]["brier"] += .10
        with self.assertRaisesRegex(ValueError, "p38_goal_event_weighted_score_drift"):
            audit_existing_v8(p)

    def test_group_label_tamper_blocked(self):
        p = consistent_payload()
        p["by_league"][LEAGUES[0]]["by_model"]["goals_only"]["events"]["btts_yes"]["actual_positives"] += 1
        with self.assertRaises(ValueError):
            audit_existing_v8(p)

    def test_missing_event_blocked(self):
        p = consistent_payload()
        del p["pooled"]["by_model"]["baseline"]["events"]["total_8plus"]
        with self.assertRaisesRegex(ValueError, "p38_missing_goal_tail_event"):
            audit_existing_v8(p)

    def test_forecast_tail_monotonicity_blocked(self):
        p = consistent_payload()
        item = p["pooled"]["by_model"]["baseline"]["events"]["total_8plus"]
        item["mean_prediction"] = .4
        item["prediction_minus_actual_pp"] = round(100 * (.4 - item["actual_rate"]), 4)
        with self.assertRaisesRegex(ValueError, "p38_goal_tail_monotonicity_violated"):
            audit_existing_v8(p)

    def test_boolean_counts_and_nan_scores_blocked(self):
        p = consistent_payload()
        p["matched_past_fixtures"] = True
        with self.assertRaisesRegex(ValueError, "p38_wrong_archive_source_or_cohort"):
            audit_existing_v8(p)
        p = consistent_payload()
        p["pooled"]["by_model"]["baseline"]["events"]["over_2_5"]["brier"] = float("nan")
        with self.assertRaisesRegex(ValueError, "p38_event_frequency_or_brier_invalid"):
            audit_existing_v8(p)

    def test_real_git_blob_algorithm(self):
        import hashlib
        self.assertEqual(git_blob_sha(b"abc"), hashlib.sha1(b"blob 3" + bytes([0]) + b"abc").hexdigest())

    def test_missing_source_report_is_blocked_and_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.json"
            args = ["--source", str(Path(tmp) / "not-found"), "--output", str(out)]
            self.assertEqual(main(args), 1)
            self.assertEqual(json.loads(out.read_text())["status"], "P38_SOURCE_OR_SCORE_AUDIT_BLOCKED")
            self.assertEqual(main(args), 2)


if __name__ == "__main__":
    unittest.main()
