"""P2.3 score-matrix-sourced multi-goal and 1X2 reliability regression tests."""
from __future__ import annotations

import copy
from datetime import date, timedelta
import unittest

from scripts.m100_archive_challenger_benchmark import evaluate_archive
from scripts.m100_p23_reliability_tail_audit import (
    CANDIDATES, GOAL_BUCKETS, _tail_events_from_buckets,
    audit_tail_reliability,
)
from scripts.m100_p23_full_archive_tail_replay import (
    verify_p23_same_fixture_report,
)
from test_m100_archive_challenger_benchmark import synthetic


def fake_full_cohort():
    bases = ("2024-08-01", "2025-08-01", "2026-08-01")
    leagues = ("england_premier_league", "spain_la_liga",
               "germany_bundesliga", "italy_serie_a", "france_ligue_1")
    base_bucket = (.07, .17, .26, .21, .14, .08, .04, .02, .01)
    assert abs(sum(base_bucket) - 1.0) < 1e-10
    buckets = dict(zip(GOAL_BUCKETS, base_bucket))
    tail = _tail_events_from_buckets(buckets)
    tail["btts_yes"] = .51
    probs = {"baseline": {"H": .46, "D": .27, "A": .27},
             "goals_only": {"H": .45, "D": .27, "A": .28},
             "goals_xg_blend_50": {"H": .455, "D": .27, "A": .275}}
    rows = []
    for season, start in enumerate(bases):
        for index in range(120 if season < 2 else 90):
            match_id = f"fixture:{season}:{index}"
            played = (date.fromisoformat(start) +
                      timedelta(days=index)).isoformat()
            rows.append({
                "match_id": match_id, "date": played,
                "competition": leagues[index % 5],
                "actual_goals": {"home": (index + season) % 6,
                                 "away": (index * 3 + season) % 4},
                "per_variant": {
                    v: {"1x2": dict(probs[v]),
                        "goal_buckets": dict(buckets),
                        "events": dict(tail)} for v in CANDIDATES}})
    return rows


def synthetic_p22_report():
    audit = audit_tail_reliability(fake_full_cohort())
    base = {}
    for variant in CANDIDATES:
        scores = audit["pooled"][variant]
        base[variant] = {
            "matches": 330,
            "log_loss": scores["proper_score_metrics"]["1x2_log_loss"],
            "multiclass_brier":
                scores["proper_score_metrics"]["1x2_multiclass_brier"],
            "over_2_5_brier": scores["total_goal_events"]["over_2_5"]["brier"],
            "over_3_5_brier": scores["total_goal_events"]["over_3_5"]["brier"],
            "btts_brier": scores["total_goal_events"]["btts_yes"]["brier"]}
    return {
        "status": "FIVE_LEAGUE_THREE_CANDIDATE_PAIRED_CALENDAR_RESEARCH_ONLY",
        "production_ready": False, "selection_recommendation": "NO_CALL",
        "verified_source_body_integrity_replay": {"archive_source_bodies": 45},
        "total_same_fixture_matched_forecasts": 330,
        "pooled_proper_scores_and_direction_accuracy": base,
        "p23_goal_tail_reliability": audit,
    }


class P23GoalTailAuditTests(unittest.TestCase):
    def test_complete_three_periods_five_leagues_are_separately_reconciled(self):
        rows = fake_full_cohort()
        frozen = copy.deepcopy(rows)
        report = audit_tail_reliability(rows)
        self.assertEqual(report["fixtures"], 330)
        self.assertEqual(len(report["by_league"]), 5)
        self.assertEqual({k: x["fixtures"] for k, x in report["by_period"].items()},
                         {"2024_25": 120, "2025_26": 120,
                          "2026_27_partial": 90})
        self.assertEqual(report["paired_calendar_day_uncertainty"]["calendar_days"], 330)
        for variant in CANDIDATES:
            card = report["pooled"][variant]
            self.assertEqual(card["fixtures"], 330)
            self.assertEqual(sum(x["actual_count"]
                                 for x in card["total_goal_buckets"].values()), 330)
            self.assertEqual(set(card["total_goal_events"]),
                             set(report["tail_event_labels"]))
            for label, item in card["1x2_reliability"].items():
                self.assertEqual(sum(b["count"] for b in item["bins"]), 330)
                self.assertFalse(item["posthoc_probability_reweighting_performed"])
        self.assertEqual(rows, frozen)
        self.assertFalse(report["production_ready"])

    def test_real_btts_event_does_not_follow_total_bucket_marginals(self):
        rows = fake_full_cohort()
        original = audit_tail_reliability(rows)["pooled"]["baseline"][
            "total_goal_events"]["btts_yes"]["brier"]
        for row in rows:
            row["per_variant"]["baseline"]["events"]["btts_yes"] = 0.1
        changed = audit_tail_reliability(rows)["pooled"]["baseline"][
            "total_goal_events"]["btts_yes"]["brier"]
        self.assertNotEqual(original, changed)

    def test_tail_event_must_reconcile_0_to_7_and_8plus_mass(self):
        data = fake_full_cohort()
        data[0]["per_variant"]["baseline"]["events"]["total_6plus"] += .02
        with self.assertRaisesRegex(ValueError, "tail_event_disagrees"):
            audit_tail_reliability(data)

    def test_goal_bucket_mass_tampering_blocked(self):
        data = fake_full_cohort()
        data[4]["per_variant"]["goals_only"]["goal_buckets"]["8+"] = .20
        with self.assertRaisesRegex(ValueError, "invalid_total_goal_bucket"):
            audit_tail_reliability(data)

    def test_prediction_probability_missing_or_out_of_range_is_rejected(self):
        for invalid in (-0.1, float("nan"), float("inf"), True, None):
            data = fake_full_cohort()
            data[0]["per_variant"]["baseline"]["1x2"]["H"] = invalid
            with self.subTest(invalid=invalid), self.assertRaisesRegex(
                    ValueError, "invalid_1x2_probability"):
                audit_tail_reliability(data)

    def test_duplicate_match_identity_and_missing_candidate_blocked(self):
        data = fake_full_cohort()
        data[1]["match_id"] = data[0]["match_id"]
        with self.assertRaisesRegex(ValueError, "missing_duplicate"):
            audit_tail_reliability(data)
        data = fake_full_cohort()
        del data[0]["per_variant"]["goals_only"]
        with self.assertRaisesRegex(ValueError, "missing_or_extra_fixed_candidate"):
            audit_tail_reliability(data)

    def test_drop_latest_period_must_not_silently_change_denominator(self):
        data = [r for r in fake_full_cohort()
                if r["date"] < "2026-08-01"]
        with self.assertRaisesRegex(ValueError, "missing_full_declared_calendar_period"):
            audit_tail_reliability(data)

    def test_rare_eight_plus_event_is_not_advertised_as_calibrated(self):
        result = audit_tail_reliability(fake_full_cohort())
        event = result["pooled"]["baseline"]["total_goal_events"]["total_8plus"]
        self.assertTrue(event["rare_event_under_50_positives"])
        self.assertLess(event["actual_count"], 50)
        self.assertFalse(result["untouched_prospective_holdout_passed"])

    def test_export_matches_exact_underlying_score_matrix_mass(self):
        rows = synthetic(110)
        r = evaluate_archive(
            rows, history_start="2022-01-01", evaluation_start="2022-03-10",
            evaluation_end="2022-04-20", max_evaluated=100,
            variants=CANDIDATES,
            grade_asian_handicap_proper_scores=True,
            capture_tail_reliability_rows=True)
        self.assertTrue(r["tail_probability_export_is_retrospective_not_frozen"])
        self.assertEqual(r["actual_compared_fixtures"], 42)
        tail = r["research_case_reliability_tail_rows"]
        self.assertEqual(len(tail), 42)
        for case in tail:
            self.assertEqual(set(case["per_variant"]), set(CANDIDATES))
            for v in CANDIDATES:
                p = case["per_variant"][v]
                self.assertAlmostEqual(sum(p["goal_buckets"].values()), 1.0)
                self.assertAlmostEqual(sum(p["1x2"].values()), 1.0)
                self.assertAlmostEqual(p["events"]["over_3_5"],
                                       p["events"]["total_4plus"])
        self.assertFalse(r["production_ready"])

    def test_future_actual_result_change_cannot_affect_frozen_historical_probabilities(self):
        history = synthetic(110)
        args = dict(history_start="2022-01-01",
                    evaluation_start="2022-03-10", evaluation_end="2022-04-20",
                    max_evaluated=100, variants=CANDIDATES,
                    grade_asian_handicap_proper_scores=True,
                    capture_tail_reliability_rows=True)
        initial = evaluate_archive(history, **args)[
            "research_case_reliability_tail_rows"]
        changed = copy.deepcopy(history)
        last = next(r for r in changed if r["date"] == initial[-1]["date"])
        last.update(home_goals=15, away_goals=7,
                    home_xg=5.5, away_xg=.5)
        after = evaluate_archive(changed, **args)[
            "research_case_reliability_tail_rows"]
        self.assertEqual(
            [r["per_variant"] for r in initial],
            [r["per_variant"] for r in after])
        self.assertNotEqual(initial[-1]["actual_goals"], after[-1]["actual_goals"])

    def test_old_benchmark_does_not_emit_tail_probability_without_explicit_request(self):
        r = evaluate_archive(
            synthetic(110), history_start="2022-01-01",
            evaluation_start="2022-03-10", evaluation_end="2022-04-20",
            max_evaluated=100, variants=CANDIDATES)
        self.assertNotIn("research_case_reliability_tail_rows", r)
        with self.assertRaisesRegex(ValueError, "invalid_tail_reliability_capture_flag"):
            evaluate_archive(
                synthetic(110), history_start="2022-01-01",
                evaluation_start="2022-03-10", evaluation_end="2022-04-20",
                max_evaluated=100, variants=CANDIDATES,
                capture_tail_reliability_rows="yes")

    def test_p22_p23_scores_must_be_identical_for_1x2_ou_and_btts(self):
        report = synthetic_p22_report()
        checked = verify_p23_same_fixture_report(report)
        self.assertEqual(checked["compared_matches"], 330)
        self.assertTrue(checked["same_fixture_1x2_ou_btts_rebuilt"])
        self.assertFalse(checked["production_ready"])
        report["pooled_proper_scores_and_direction_accuracy"]["baseline"][
            "over_2_5_brier"] += .003
        with self.assertRaisesRegex(ValueError, "p23_reliability_disagrees"):
            verify_p23_same_fixture_report(report)

    def test_raw_source_body_requirement_cannot_be_skipped(self):
        report = synthetic_p22_report()
        report["verified_source_body_integrity_replay"][
            "archive_source_bodies"] = 44
        with self.assertRaisesRegex(ValueError, "full_source_verified_p22_audit"):
            verify_p23_same_fixture_report(report)

    def test_too_few_matches_cannot_claim_calibration(self):
        with self.assertRaisesRegex(ValueError, "incomplete_or_unpredeclared"):
            audit_tail_reliability(fake_full_cohort()[:190])


if __name__ == "__main__":
    unittest.main()
