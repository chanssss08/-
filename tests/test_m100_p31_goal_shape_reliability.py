"""M100 P3.1 exact 500 synthetic fixtures, four-way Brier and fail-closed IDs."""
import copy
from datetime import date, timedelta
import math
import unittest

from m100_goal_shape_risk import profile_goal_shape
from scripts.m100_p31_goal_shape_reliability import (
    CANDIDATES, EVENTS, LEAGUES, PERIODS, _actual_events,
    _profile_events, _single_scores, _hash, audit_goal_shape_reliability,
)


def sample_matrix(shadow=False):
    matrix = [[0.] * 6 for _ in range(6)]
    cells = {
        (0, 0): .10, (1, 1): .10, (3, 0): .25, (2, 1): .20,
        (0, 3): .15, (5, 0): .10, (0, 1): .10,
    }
    if shadow:
        cells[(3, 0)] -= .05
        cells[(0, 1)] += .05
    for (h, a), value in cells.items():
        matrix[h][a] = value
    return matrix


def sample_rows():
    profiles = {
        mode: {k: profile_goal_shape(sample_matrix(mode == "joint"))["events"][k]
               for k in EVENTS}
        for mode in ("original", "joint")}
    periods_n = {"2024_25": 40, "2025_26": 40, "2026_27_partial": 20}
    rows = []
    for period, (begin, end) in PERIODS.items():
        for day in range(periods_n[period]):
            for ix, league in enumerate(LEAGUES):
                goals = [(3, 0), (1, 1), (0, 3), (5, 0), (0, 1)][ix]
                rows.append({
                    "date": (date.fromisoformat(begin) + timedelta(days=day)).isoformat(),
                    "match_id": f"{period}-{day}-{ix}",
                    "competition": league,
                    "actual_goals": {"home": goals[0], "away": goals[1]},
                    "per_variant": {
                        candidate: copy.deepcopy(profiles) for candidate in CANDIDATES},
                })
    summary = {
        period: {"fixtures": n * len(LEAGUES),
                 "by_league": {league: {"fixtures": n} for league in LEAGUES}}
        for period, n in periods_n.items()}
    parent = {
        "status": "P29_COHERENT_JOINT_SCORE_MATRIX_RESEARCH_ONLY",
        "fixtures": len(rows), "source_p28_original_case_sha256": _hash(rows),
        "candidate_results": {
            c: {"by_period": copy.deepcopy(summary)} for c in CANDIDATES},
        "production_ready": False, "selection_recommendation": "NO_CALL",
    }
    return rows, parent


class P31ScoreShapeMathTests(unittest.TestCase):
    def events(self):
        full = profile_goal_shape(sample_matrix())["events"]
        return {name: full[name] for name in EVENTS}

    def test_fourclass_probability_mass_and_partition(self):
        four = _profile_events(self.events())
        self.assertAlmostEqual(sum(four), 1.)
        for actual, expected in zip(four, (.2, .5, .1, .2)):
            self.assertAlmostEqual(actual, expected)

    def test_5_0_is_over_but_does_not_imply_btts(self):
        actual, group = _actual_events({"home": 5, "away": 0})
        self.assertEqual(group, 1)
        self.assertTrue(actual["one_sided_5plus"])
        self.assertTrue(actual["home_wins_by_3plus"])
        self.assertFalse(actual["btts_yes"])

    def test_1_1_is_btts_without_over(self):
        actual, group = _actual_events({"home": 1, "away": 1})
        self.assertEqual(group, 2)
        self.assertTrue(actual["btts_yes"])
        self.assertFalse(actual["over_2_5"])

    def test_probability_partition_tamper_is_rejected(self):
        p = self.events()
        p["over_2_5_without_btts"] += .05
        with self.assertRaisesRegex(ValueError, "partition_drift"):
            _profile_events(p)

    def test_three_goal_winning_margin_cannot_exceed_over_total(self):
        # These P(3+ margin) fields appear plausible individually but
        # cannot coexist with P(total >= 3) from the exact same grid.
        p = self.events()
        self.assertAlmostEqual(p["over_2_5"], 0.7)
        p["home_wins_by_3plus"] = 0.99
        with self.assertRaisesRegex(
                ValueError, "p32_joint_three_goal_margin_event_inconsistent"):
            _profile_events(p)

    def test_one_sided_three_goal_scores_force_three_goal_winning_margin(self):
        p = self.events()
        self.assertAlmostEqual(p["one_sided_3plus"], 0.5)
        p["home_wins_by_3plus"] = 0.0
        p["away_wins_by_3plus"] = 0.0
        with self.assertRaisesRegex(
                ValueError, "p32_joint_three_goal_margin_event_inconsistent"):
            _profile_events(p)

    def test_three_goal_margin_with_both_teams_scoring_is_allowed(self):
        # A 4-1 score contributes to winning margin 3+ but not to
        # the one-sided/no-BTTS tail. New guard must not reject this.
        p = self.events()
        p["home_wins_by_3plus"] += 0.1
        self.assertGreater(
            sum(p[k] for k in ("home_wins_by_3plus",
                              "away_wins_by_3plus")),
            p["one_sided_3plus"])
        self.assertAlmostEqual(sum(_profile_events(p)), 1.0)

    def test_nonfinite_negative_and_boolean_rejected(self):
        for bad in (float("nan"), float("inf"), -0.01, True):
            with self.subTest(bad=bad):
                p = self.events()
                p["btts_yes"] = bad
                with self.assertRaises(ValueError):
                    _profile_events(p)

    def test_proper_score_for_5_0_uses_no_btts_over_class(self):
        events = self.events()
        actual, group = _actual_events({"home": 5, "away": 0})
        score = _single_scores(events, actual, group)
        self.assertAlmostEqual(score["over_btts_fourclass_log_loss"], -math.log(.5))
        self.assertAlmostEqual(score["one_sided_5plus_brier"], (.1 - 1) ** 2)


class P31SourceCohortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.report = sample_rows()

    def test_all_500_cases_reconciled_across_three_variants_and_five_leagues(self):
        original = copy.deepcopy(self.rows)
        prior = copy.deepcopy(self.report)
        result = audit_goal_shape_reliability(original, joint_report=prior)
        self.assertEqual(result["fixtures"], 500)
        self.assertEqual(result["original_fixture_id_sha256"], _hash(original))
        self.assertEqual(set(result["candidate_results"]), set(CANDIDATES))
        for model in CANDIDATES:
            periods = result["candidate_results"][model]["by_period"]
            self.assertEqual(
                [periods[p]["fixtures"] for p in PERIODS], [200, 200, 100])
            for p in PERIODS:
                self.assertEqual(set(periods[p]["by_league"]), set(LEAGUES))
                self.assertEqual(periods[p]["paired_calendar_day_uncertainty"]["replicates"], 200)
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["new_model_parameters_learned"])
        self.assertFalse(result["historical_prematch_source_availability_verified"])
        self.assertEqual(result["selection_recommendation"], "NO_CALL")
        self.assertEqual(original, self.rows)
        self.assertEqual(prior, self.report)

    def test_actual_four_way_partition_and_rare_event_flags(self):
        result = audit_goal_shape_reliability(self.rows, joint_report=self.report)
        period = result["candidate_results"]["baseline"]["by_period"]["2024_25"]
        self.assertEqual(period["joint_outcome_partition_counts"],
                         {"over_btts": 0, "over_no_btts": 120,
                          "under_btts": 40, "under_no_btts": 40})
        self.assertEqual(period["event_reliability"]["one_sided_3plus"]["observed_count"], 120)
        rare = period["event_reliability"]["one_sided_5plus"]
        self.assertEqual(rare["observed_count"], 40)
        self.assertTrue(rare["rare_event_below_50_observations"])

    def test_wrong_original_fixture_sha_blocks_all(self):
        parent = copy.deepcopy(self.report)
        parent["source_p28_original_case_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "checksum_mismatch"):
            audit_goal_shape_reliability(self.rows, joint_report=parent)

    def test_wrong_source_gate_cannot_promote(self):
        parent = copy.deepcopy(self.report)
        parent["production_ready"] = True
        with self.assertRaisesRegex(ValueError, "complete_original_p29"):
            audit_goal_shape_reliability(self.rows, joint_report=parent)

    def test_duplicate_fixture_rejected(self):
        rows = copy.deepcopy(self.rows)
        rows[1]["match_id"] = rows[0]["match_id"]
        parent = copy.deepcopy(self.report)
        parent["source_p28_original_case_sha256"] = _hash(rows)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit_goal_shape_reliability(rows, joint_report=parent)

    def test_wrong_league_denominator_rejected(self):
        parent = copy.deepcopy(self.report)
        parent["candidate_results"]["baseline"]["by_period"]["2024_25"][
            "by_league"][LEAGUES[0]]["fixtures"] -= 1
        with self.assertRaisesRegex(ValueError, "league_original_market_denominator"):
            audit_goal_shape_reliability(self.rows, joint_report=parent)

    def test_wrong_period_denominator_rejected(self):
        parent = copy.deepcopy(self.report)
        parent["candidate_results"]["baseline"]["by_period"]["2024_25"][
            "fixtures"] -= 1
        with self.assertRaisesRegex(ValueError, "chronological_original_market_denominator"):
            audit_goal_shape_reliability(self.rows, joint_report=parent)

    def test_full_cohort_rejects_impossible_margin_probability(self):
        rows = copy.deepcopy(self.rows)
        # Original per-fixture SHA binds identity, not numerical event fields:
        # a malicious/malformed score payload must still fail in the audit.
        profile = rows[0]["per_variant"]["baseline"]["original"]
        profile["home_wins_by_3plus"] = 0.99
        self.assertAlmostEqual(
            profile["over_2_5"],
            self.rows[0]["per_variant"]["baseline"]["original"]["over_2_5"])
        with self.assertRaisesRegex(
                ValueError, "p32_joint_three_goal_margin_event_inconsistent"):
            audit_goal_shape_reliability(rows, joint_report=self.report)

    def test_missing_one_candidate_profile_rejected(self):
        rows = copy.deepcopy(self.rows)
        del rows[0]["per_variant"]["goals_only"]
        with self.assertRaisesRegex(ValueError, "candidate_or_goal_shape_missing"):
            audit_goal_shape_reliability(rows, joint_report=self.report)

    def test_invalid_observed_final_score_rejected(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["actual_goals"]["away"] = -1
        with self.assertRaisesRegex(ValueError, "invalid_90_minute_label"):
            audit_goal_shape_reliability(rows, joint_report=self.report)

    def test_target_day_beyond_fixed_period_rejected(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["date"] = "2027-01-01"
        parent = copy.deepcopy(self.report)
        parent["source_p28_original_case_sha256"] = _hash(rows)
        with self.assertRaisesRegex(ValueError, "out_of_scope"):
            audit_goal_shape_reliability(rows, joint_report=parent)


if __name__ == "__main__":
    unittest.main()
