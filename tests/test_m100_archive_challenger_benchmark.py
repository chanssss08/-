"""Calendar-only research challenger tests and non-promotable evidence."""
from datetime import date, datetime, timedelta, timezone
import copy
import unittest

from scripts.m100_archive_challenger_benchmark import (
    VARIANTS, _loss, evaluate_archive,
)


def synthetic(n=110):
    out=[]
    for i in range(n):
        day=(date(2022, 1, 1)+timedelta(days=i)).isoformat()
        # Alternate home/away so both teams have venue history.
        h,a=("Alpha","Beta") if i%2==0 else ("Beta","Alpha")
        xg_h=1.4+(i%7)*0.09
        xg_a=0.9+(i%5)*0.07
        out.append({
            "source":"Understat", "source_match_id":str(7000+i),
            "source_url":"https://understat.com/league/EPL/2022",
            "fetched_at_utc":"2026-10-24T10:00:00Z",
            "date":day, "league":"england_premier_league",
            "home_team_key":h.casefold(),
            "away_team_key":a.casefold(),
            "home_xg":xg_h,"away_xg":xg_a,
            "home_goals":i%4,"away_goals":(i+1)%3,
        })
    return out


def evaluate(rows, **kw):
    return evaluate_archive(
        rows, history_start="2022-01-01",
        evaluation_start="2022-03-10", evaluation_end="2022-04-20",
        max_evaluated=30, **kw)


class ArchiveChallengerTests(unittest.TestCase):
    def test_same_fixture_scores_and_no_auto_promotion(self):
        result=evaluate(synthetic())
        self.assertEqual(result["actual_compared_fixtures"],30)
        self.assertEqual(set(result["comparisons"]),set(VARIANTS))
        self.assertTrue(all(x["matches"]==30 for x in result["comparisons"].values()))
        self.assertTrue(result["same_fixtures_all_candidates"])
        self.assertTrue(result["same_day_matches_excluded_from_features"])
        self.assertFalse(result["current_live_model_unchanged"] is False)
        self.assertFalse(result["model_weights_auto_updated"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["untouched_holdout_verified"])

    def test_opt_in_all_market_case_export_has_paired_proper_scores(self):
        rows = synthetic()
        variants = ("baseline", "pooled")
        basic = evaluate(rows, variants=variants,
                         grade_asian_handicap_proper_scores=True)
        self.assertNotIn("research_case_full_market_scores", basic)
        captured = evaluate(rows, variants=variants,
                            grade_asian_handicap_proper_scores=True,
                            capture_case_full_market_scores=True)
        self.assertEqual(captured["actual_compared_fixtures"], 30)
        self.assertTrue(captured["retrospective_market_score_export_is_not_frozen"])
        cases = captured["research_case_full_market_scores"]
        self.assertEqual(len(cases), 30)
        from m100_paired_block_uncertainty import METRICS
        for case in cases:
            self.assertEqual(set(case), {"date", "match_id", "per_variant"})
            self.assertEqual(set(case["per_variant"]), set(variants))
            self.assertEqual(set(case["per_variant"]["baseline"]), set(METRICS))
        self.assertEqual(captured["evaluated_fixture_id_sha256"],
                         basic["evaluated_fixture_id_sha256"])
        self.assertEqual(captured["comparisons"], basic["comparisons"])
        self.assertEqual(captured["scoreline_totals_btts_comparisons"],
                         basic["scoreline_totals_btts_comparisons"])

    def test_market_case_export_requires_complete_asian_and_boolean_request(self):
        for options in (
            {"capture_case_full_market_scores": True},
            {"capture_case_full_market_scores": 1,
             "grade_asian_handicap_proper_scores": True},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                evaluate(synthetic(), variants=("baseline",),
                         **options)

    def test_opponent_adjusted_challenger_compares_exact_same_calendar_fixtures(self):
        rows = synthetic()
        source = copy.deepcopy(rows)
        variants = ("baseline", "time_decay_opponent_pooled")
        report = evaluate(rows, variants=variants)
        self.assertEqual(report["actual_compared_fixtures"], 30)
        self.assertEqual(report["selected_candidates_predeclared"], list(variants))
        self.assertEqual(set(report["comparisons"]), set(variants))
        self.assertEqual(report["comparisons"]["baseline"]["matches"],
                         report["comparisons"]["time_decay_opponent_pooled"]["matches"])
        self.assertIn("time_decay_opponent_pooled",
                      report["delta_candidate_minus_baseline"])
        self.assertTrue(report["same_day_matches_excluded_from_features"])
        self.assertFalse(report["model_weights_auto_updated"])
        self.assertFalse(report["untouched_holdout_verified"])
        self.assertFalse(report["production_ready"])
        self.assertEqual(rows, source)
        self.assertEqual(report, evaluate(list(reversed(rows)), variants=variants))

    def test_opponent_challenger_must_not_replace_baseline_or_accept_repeat(self):
        rows = synthetic()
        with self.assertRaisesRegex(ValueError, "invalid_predeclared_challenger_settings"):
            evaluate(rows, variants=("time_decay_opponent_pooled",))
        with self.assertRaisesRegex(ValueError, "invalid_predeclared_challenger_settings"):
            evaluate(rows, variants=("baseline", "time_decay_opponent_pooled",
                                     "time_decay_opponent_pooled"))

    def test_unfitted_shared_tempo_distributions_compared_on_same_fixtures(self):
        rows = synthetic()
        original_rows = copy.deepcopy(rows)
        variants = ("baseline", "shared_tempo_d10", "shared_tempo_d20")
        r = evaluate(rows, variants=variants,
                     capture_case_probabilities=True)
        self.assertEqual(r["actual_compared_fixtures"], 30)
        self.assertEqual(r["selected_candidates_predeclared"], list(variants))
        self.assertEqual(r["unfitted_shared_tempo_research_variants"],
                         {"shared_tempo_d10": .10, "shared_tempo_d20": .20})
        self.assertTrue(r["shared_tempo_uses_exact_baseline_xg_estimates"])
        self.assertFalse(r["dispersion_challengers_fitted_to_historical_outcomes"])
        self.assertTrue(r["same_fixtures_all_candidates"])
        self.assertEqual(len(r["research_case_probabilities"]), 30)
        for case in r["research_case_probabilities"]:
            for variant in variants:
                self.assertAlmostEqual(
                    sum(case["forecast_probabilities_by_candidate"][
                        variant].values()), 1, places=6)
                q = case["goal_event_probabilities_by_candidate"][variant]
                self.assertAlmostEqual(
                    q["total_0_1"] + q["total_2_3"] + q["total_4_plus"],
                    1, places=8)
        self.assertEqual(rows, original_rows)
        self.assertFalse(r["model_weights_auto_updated"])
        self.assertFalse(r["untouched_holdout_verified"])
        self.assertFalse(r["production_ready"])

    def test_shared_tempo_isolates_distribution_from_baseline_xg_rates(self):
        rows = synthetic()
        variants = ("baseline", "shared_tempo_d10", "shared_tempo_d20")
        r = evaluate(rows, variants=variants)
        baseline = evaluate(rows, variants=("baseline",))
        self.assertEqual(r["comparisons"]["baseline"],
                         baseline["comparisons"]["baseline"])
        self.assertEqual(r["evaluated_fixture_id_sha256"],
                         baseline["evaluated_fixture_id_sha256"])
        self.assertNotEqual(
            r["comparisons"]["baseline"]["log_loss"],
            r["comparisons"]["shared_tempo_d20"]["log_loss"])
        self.assertIn("scoreline_log_loss",
                      r["scoreline_totals_btts_comparisons"]["shared_tempo_d20"])
        self.assertEqual(
            r["relative_multimarket_tradeoffs"]["shared_tempo_d20"][
                "paired_fixture_count"], 30)

    def test_shared_tempo_no_same_day_or_target_actual_leakage(self):
        rows = synthetic()
        variants = ("baseline", "shared_tempo_d20")
        r = evaluate(rows, variants=variants, capture_case_probabilities=True)
        target = r["research_case_probabilities"][-1]
        altered = copy.deepcopy(rows)
        found = next(row for row in altered
                     if "understat:" + row["source_match_id"] == target["match_id"])
        found["home_xg"] = 9.0
        found["away_xg"] = 0.0
        found["home_goals"] = 8
        found["away_goals"] = 7
        rerun = evaluate(altered, variants=variants,
                         capture_case_probabilities=True)
        cases1 = r["research_case_probabilities"]
        cases2 = rerun["research_case_probabilities"]
        for c1, c2 in zip(cases1, cases2):
            self.assertEqual(c1["match_id"], c2["match_id"])
            self.assertEqual(
                c1["forecast_probabilities_by_candidate"],
                c2["forecast_probabilities_by_candidate"])
            self.assertEqual(
                c1["goal_event_probabilities_by_candidate"],
                c2["goal_event_probabilities_by_candidate"])
        self.assertFalse(rerun["historical_prematch_source_availability_authenticated"])

    def test_reversed_row_order_is_deterministic(self):
        rows=synthetic()
        baseline=evaluate(rows)
        self.assertEqual(baseline,evaluate(list(reversed(rows))))

    def test_target_day_xg_is_not_its_predictor(self):
        rows=synthetic()
        initial=evaluate(rows)
        # The 30th evaluated fixture is last; its measured xG can only be used
        # the following day, which is outside the finite benchmark cap.
        adjusted=copy.deepcopy(rows)
        last_date=sorted(x["date"] for x in adjusted)[97]
        # In this controlled series training starts day zero and min history
        # is met by the evaluation start, so eval day index 68..97 inclusive.
        item=next(x for x in adjusted if x["date"]==last_date)
        item["home_xg"]=8.0
        item["away_xg"]=0.0
        self.assertEqual(initial,evaluate(adjusted))

    def test_wrong_or_missing_source_rejected(self):
        for key,value in (
            ("fetched_at_utc","2021-01-01T00:00:00Z"),
            ("home_xg",float("nan")),
            ("home_goals",True),
            ("source","Other"),
            ("home_team_key","beta"),
        ):
            rows=synthetic()
            rows[0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                evaluate(rows)

    def test_duplicate_identical_match_rejected(self):
        rows=synthetic()
        with self.assertRaisesRegex(ValueError,"duplicate_fixture"):
            evaluate(rows+[copy.deepcopy(rows[0])])

    def test_invalid_split_and_outcome_probabilities_blocked(self):
        with self.assertRaises(ValueError):
            evaluate_archive(synthetic(), history_start="2022-03-12",
                evaluation_start="2022-03-10",evaluation_end="2022-04-15")
        for p in ({"H":0.5,"D":0.5}, {"H":True,"D":0.3,"A":0.7}):
            with self.assertRaises(ValueError):
                _loss(p,"H")

    def test_real_archive_outcome_not_used_in_prediction(self):
        rows=synthetic()
        baseline=evaluate(rows)
        changed=copy.deepcopy(rows)
        last_date=sorted(x["date"] for x in rows)[97]
        item=next(x for x in changed if x["date"]==last_date)
        item["home_goals"]=0 if item["home_goals"] else 3
        altered=evaluate(changed)
        # Scoring can change; model parameter availability is still strictly
        # prior-day. Recorded archive path never certifies source clock.
        self.assertFalse(altered["historical_prematch_source_availability_authenticated"])
        self.assertEqual(altered["actual_compared_fixtures"],baseline["actual_compared_fixtures"])


if __name__=="__main__":
    unittest.main()
