"""Synthetic P1.7 regressions: no full historical replay/real prediction claim."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.m100_class_event_bias_audit import (
    EVENTS, PERIODS, LEAGUES, score_cases, replay_inspected_seasons,
    run_bound_replay, main,
)


def make_case(mid, date, *, actual="H", home=4, away=0):
    total = home + away
    return {
        "match_id": mid, "date": date, "actual": actual,
        "forecast_probabilities_by_candidate": {
            "baseline": {"H": 0.6, "D": 0.2, "A": 0.2}},
        "goal_event_probabilities_by_candidate": {"baseline": {
            "over_2_5": 0.55, "over_3_5": 0.35, "btts_yes": 0.42,
            "total_0_1": 0.25, "total_2_3": 0.40, "total_4_plus": 0.35}},
        "actual_binary_events": {
            "over_2_5": total > 2, "over_3_5": total > 3,
            "btts_yes": home > 0 and away > 0,
            "total_0_1": total <= 1, "total_2_3": 2 <= total <= 3,
            "total_4_plus": total >= 4},
    }


def make_full_cohorts():
    source_rows, mapping = [], {}
    for period, (_, start, end) in PERIODS.items():
        for lg in LEAGUES:
            cases = []
            for i in range(60):
                mid = f"understat:{period}-{lg}-{i}"
                case = make_case(mid, start)
                cases.append(case)
                source_rows.append({"source_match_id": mid.split(":", 1)[1],
                                    "league": lg, "date": start,
                                    "home_goals": 4, "away_goals": 0})
            mapping[(period, lg)] = cases
    return source_rows, mapping


def mocked_evaluator(mapping):
    def evaluator(rows, *, league, history_start, evaluation_start,
                  evaluation_end, max_evaluated, variants,
                  capture_case_probabilities,
                  grade_asian_handicap_proper_scores):
        assert max_evaluated == 2000
        assert variants == ("baseline",)
        assert capture_case_probabilities and grade_asian_handicap_proper_scores
        period = next(k for k, v in PERIODS.items()
                      if v == (history_start, evaluation_start, evaluation_end))
        cases = mapping[(period, league)]
        scored = score_cases(cases, minimum=1)
        return {
            "status": "DATE_ORDERED_ARCHIVE_CHALLENGER_DIAGNOSTIC_NOT_FORWARD_VALIDATION",
            "league": league, "historical_start": history_start,
            "evaluation_start": evaluation_start, "evaluation_end": evaluation_end,
            "selected_candidates_predeclared": ["baseline"],
            "same_fixtures_all_candidates": True,
            "same_day_matches_excluded_from_features": True,
            "historical_prematch_source_availability_authenticated": False,
            "untouched_holdout_verified": False, "production_ready": False,
            "market_free_asian_handicap_proper_score_metrics_computed": True,
            "actual_compared_fixtures": len(cases), "evaluation_sample_cap": 2000,
            "excluded": {}, "research_case_probabilities": cases,
            "evaluated_fixture_id_sha256": scored["fixture_ids_sha256"],
            "comparisons": {"baseline": {
                "log_loss": round(scored["mean_1x2_log_loss"], 6),
                "multiclass_brier": round(scored["mean_multiclass_brier"], 6),
                "single_choice_accuracy": round(scored["top_choice_accuracy"], 6),
            }},
        }
    return evaluator


class BiasAuditTests(unittest.TestCase):
    def test_valid_calibration_reports_both_classes_and_goals_without_promotion(self):
        rows = [make_case(f"understat:x{i}", "2025-08-02") for i in range(60)]
        out = score_cases(rows)
        self.assertEqual(out["fixtures"], 60)
        self.assertEqual(out["top_choice_distribution"]["H"], 60)
        self.assertEqual(out["top_choice_accuracy"], 1.0)
        self.assertEqual(out["class_and_goal_event_calibration"]["D"]["observed_rate"], 0)
        self.assertEqual(out["class_and_goal_event_calibration"]["over_3_5"]["observed_rate"], 1)
        self.assertEqual(set(out["class_and_goal_event_calibration"]), set(("H", "D", "A") + EVENTS))

    def test_incoherent_probability_mass_is_rejected(self):
        cases = [make_case(f"understat:x{i}", "2025-08-02") for i in range(60)]
        cases[0]["forecast_probabilities_by_candidate"]["baseline"]["D"] = 0.5
        with self.assertRaisesRegex(ValueError, "normalized_probability"):
            score_cases(cases)

    def test_false_goal_event_mass_is_rejected(self):
        cases = [make_case(f"understat:x{i}", "2025-08-02") for i in range(60)]
        cases[0]["goal_event_probabilities_by_candidate"]["baseline"]["total_4_plus"] = 0.1
        with self.assertRaisesRegex(ValueError, "normalized_probability"):
            score_cases(cases)

    def test_incoherent_actual_goals_and_duplicate_identity_rejected(self):
        cases = [make_case(f"understat:x{i}", "2025-08-02") for i in range(60)]
        cases[0]["actual_binary_events"]["over_3_5"] = False
        with self.assertRaisesRegex(ValueError, "actual_events"):
            score_cases(cases)
        cases = [make_case(f"understat:x{i}", "2025-08-02") for i in range(60)]
        cases[1]["match_id"] = cases[0]["match_id"]
        with self.assertRaisesRegex(ValueError, "case_identity"):
            score_cases(cases)

    def test_two_season_five_league_aggregate_from_same_cases(self):
        rows, batches = make_full_cohorts()
        result = replay_inspected_seasons(rows, evaluator=mocked_evaluator(batches))
        self.assertEqual(result["total_unique_fixtures"], 600)
        self.assertEqual(set(result["per_league_period"]), set(PERIODS))
        self.assertEqual(set(result["per_league_period"]["earlier"]), set(LEAGUES))
        self.assertFalse(result["production_ready"])
        self.assertEqual(result["selection_recommendation"], "NO_CALL")

    def test_mismatched_historical_score_rejects_original_fixture_relabel(self):
        rows, batches = make_full_cohorts()
        rows[0]["home_goals"] = 0
        rows[0]["away_goals"] = 4
        with self.assertRaisesRegex(ValueError, "original_full_time_score"):
            replay_inspected_seasons(rows, evaluator=mocked_evaluator(batches))

    def test_reused_match_identity_in_another_league_rejected(self):
        rows, batches = make_full_cohorts()
        first = batches[("earlier", LEAGUES[0])][0]["match_id"]
        batches[("later", LEAGUES[1])][0]["match_id"] = first
        with self.assertRaisesRegex(ValueError, "fixture_reused_across_leagues_or_seasons"):
            replay_inspected_seasons(rows, evaluator=mocked_evaluator(batches))

    def test_incomplete_cohort_and_altered_benchmark_metrics_rejected(self):
        rows, batches = make_full_cohorts()
        batches[("earlier", LEAGUES[0])] = batches[("earlier", LEAGUES[0])][:59]
        with self.assertRaisesRegex(ValueError, "truncated_or_incomplete"):
            replay_inspected_seasons(rows, evaluator=mocked_evaluator(batches))
        rows, batches = make_full_cohorts()
        usual = mocked_evaluator(batches)
        def corrupt(*args, **kwargs):
            report = usual(*args, **kwargs)
            report["comparisons"]["baseline"]["log_loss"] = 1.5
            return report
        with self.assertRaisesRegex(ValueError, "case_metrics_do_not_rebuild"):
            replay_inspected_seasons(rows, evaluator=corrupt)

    def test_undeclared_missing_cases_cannot_disappear_from_denominator(self):
        rows, batches = make_full_cohorts()
        usual = mocked_evaluator(batches)
        def false_exclusions(*args, **kwargs):
            out = usual(*args, **kwargs)
            out["excluded"] = {"insufficient_or_blocked_candidate": 1}
            return out
        with self.assertRaisesRegex(ValueError, "evaluation_census_not_reconciled"):
            replay_inspected_seasons(rows, evaluator=false_exclusions)

    def test_archive_byte_gate_required_before_replay(self):
        rows, batches = make_full_cohorts()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = b"\n".join(json.dumps(row).encode() for row in rows) + b"\n"
            (root / "understat_xg_2018_2026.jsonl").write_bytes(raw)
            fingerprint = hashlib.sha256(raw).hexdigest()
            def verify(_root):
                return {"status": "LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY",
                        "original_dataset_sha256": fingerprint,
                        "production_ready": False,
                        "source_identity_authenticated": False,
                        "historical_prematch_availability_verified": False}
            out = run_bound_replay(root, verification=verify,
                                   evaluator=mocked_evaluator(batches))
            self.assertTrue(out["source_integrity_gate_required_and_passed_locally"])
            self.assertEqual(out["xg_archive_sha256"], fingerprint)
            def corrupt(_root):
                return {**verify(_root), "original_dataset_sha256": "0" * 64}
            with self.assertRaisesRegex(ValueError, "archive_changed"):
                run_bound_replay(root, verification=corrupt,
                                 evaluator=mocked_evaluator(batches))
            with self.assertRaisesRegex(ValueError, "full_original_xg"):
                run_bound_replay(root, verification=lambda _: {"status": "BLOCKED"},
                                 evaluator=mocked_evaluator(batches))

    def test_existing_output_report_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "existing.json"
            path.write_text("previous_record")
            self.assertEqual(main(["--output", str(path)]), 2)
            self.assertEqual(path.read_text(), "previous_record")


if __name__ == "__main__":
    unittest.main()
