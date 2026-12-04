"""P1 ablation regression tests: all fixtures, all leagues, all eight proper scores."""
import copy
import unittest

from scripts.m100_component_ablation import (
    DIRECTION_FIELDS, LEAGUES, PAIRS, SCORE_FIELDS, STATUS, VARIANTS, summarize,
)


def cohort():
    scores_by_variant = {
        "baseline": 0.50, "time_decay": 0.52, "pooled": 0.48,
        "time_decay_pooled": 0.49, "time_decay_opponent_pooled": 0.51,
    }
    reports = {}
    for idx, league in enumerate(LEAGUES):
        n = 100
        digest = ("%064x" % (idx + 1))
        direction = {}
        markets = {}
        for variant in VARIANTS:
            score = scores_by_variant[variant]
            direction[variant] = {
                "matches": n, "log_loss": 1 + score,
                "multiclass_brier": score, "single_choice_accuracy": .5,
            }
            markets[variant] = {
                "matches": n, "fixture_identity_sha256": digest,
                **{k: score for k in SCORE_FIELDS},
            }
        reports[league] = {
            "status": "DATE_ORDERED_ARCHIVE_CHALLENGER_DIAGNOSTIC_NOT_FORWARD_VALIDATION",
            "league": league, "historical_start": "2022-08-01",
            "evaluation_start": "2025-08-01", "evaluation_end": "2026-07-31",
            "evaluation_sample_cap": 2000, "actual_compared_fixtures": n,
            "evaluated_fixture_id_sha256": digest,
            "selected_candidates_predeclared": list(VARIANTS),
            "same_fixtures_all_candidates": True,
            "same_day_matches_excluded_from_features": True,
            "market_free_asian_handicap_proper_score_metrics_computed": True,
            "historical_prematch_source_availability_authenticated": False,
            "untouched_holdout_verified": False,
            "model_weights_auto_updated": False, "production_ready": False,
            "comparisons": direction, "scoreline_totals_btts_comparisons": markets,
        }
    return reports


class ComponentAblationCleanTests(unittest.TestCase):
    def test_complete_cohort_is_deterministic_and_nonpromotable(self):
        data = cohort()
        before = copy.deepcopy(data)
        report = summarize(data)
        self.assertEqual(data, before)
        self.assertEqual(report, summarize(dict(reversed(list(data.items())))))
        self.assertEqual(report["status"], STATUS)
        self.assertEqual(report["matches"], 500)
        self.assertEqual(len(report["paired_incremental_contrasts"]), len(PAIRS))
        self.assertTrue(report["same_fixture_identity_checked_within_each_league"])
        self.assertFalse(report["model_promoted"])
        self.assertFalse(report["production_ready"])

    def test_pooling_gain_and_decay_regression_both_reported(self):
        output = summarize(cohort())["paired_incremental_contrasts"]
        pooling = output["baseline__to__pooled"]
        decay = output["pooled__to__time_decay_pooled"]
        self.assertEqual(pooling["worsened_proper_scores"], [])
        self.assertTrue(pooling["research_nonworsening_all_eight"])
        self.assertEqual(set(decay["worsened_proper_scores"]), set(SCORE_FIELDS))
        self.assertFalse(decay["research_nonworsening_all_eight"])
        self.assertGreater(decay["direction_delta_candidate_minus_reference"]["log_loss"], 0)

    def test_cannot_drop_league_or_variant(self):
        data = cohort()
        del data[LEAGUES[0]]
        with self.assertRaisesRegex(ValueError, "all_five_leagues"):
            summarize(data)
        data = cohort()
        del data[LEAGUES[0]]["comparisons"]["pooled"]
        with self.assertRaisesRegex(ValueError, "fixed_variant"):
            summarize(data)

    def test_identity_and_denominator_fail_closed(self):
        for change in ("hash", "denominator", "cap", "day", "missing_asian"):
            data = cohort()
            case = data[LEAGUES[0]]
            if change == "hash":
                case["scoreline_totals_btts_comparisons"]["pooled"]["fixture_identity_sha256"] = "f" * 64
            elif change == "denominator":
                case["scoreline_totals_btts_comparisons"]["pooled"]["matches"] = 99
            elif change == "cap":
                case["evaluation_sample_cap"] = 100
            elif change == "day":
                case["evaluation_start"] = "2025-07-01"
            elif change == "missing_asian":
                del case["scoreline_totals_btts_comparisons"]["pooled"][SCORE_FIELDS[-1]]
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize(data)

    def test_bad_source_claims_and_nonfinite_proper_scores_blocked(self):
        for change in ("source_attested", "promoted", "nan", "not_all_candidate_matrix"):
            data = cohort()
            row = data[LEAGUES[0]]
            if change == "source_attested":
                row["historical_prematch_source_availability_authenticated"] = True
            elif change == "promoted":
                row["model_weights_auto_updated"] = True
            elif change == "nan":
                row["scoreline_totals_btts_comparisons"]["pooled"][SCORE_FIELDS[0]] = float("nan")
            elif change == "not_all_candidate_matrix":
                row["market_free_asian_handicap_proper_score_metrics_computed"] = False
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize(data)

    def test_no_cross_league_market_deterioration_hidden_by_pooled_average(self):
        data = cohort()
        field = SCORE_FIELDS[-1]
        data[LEAGUES[0]]["scoreline_totals_btts_comparisons"]["pooled"][field] = .53
        result = summarize(data)
        comparison = result["paired_incremental_contrasts"]["baseline__to__pooled"]
        self.assertLess(comparison["multimarket_delta_candidate_minus_reference"][field], 0)
        self.assertFalse(comparison["research_nonworsening_all_eight"])
        self.assertFalse(comparison["production_promotion_authorized"])

    def test_invalid_calendar_dates_and_overlapping_periods_rejected(self):
        for value in ("2025-99-01", "2025-08-1", "2022-08-01"):
            data = cohort()
            data[LEAGUES[0]]["evaluation_start"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                summarize(data)

    def test_current_market_and_starting_lineups_remain_out_of_scope(self):
        output = summarize(cohort())
        self.assertFalse(output["lineup_feature_used"])
        self.assertFalse(output["live_market_prices_used"])
        self.assertFalse(output["model_parameters_changed"])
        self.assertFalse(output["paired_uncertainty_intervals_computed"])


if __name__ == "__main__":
    unittest.main()
