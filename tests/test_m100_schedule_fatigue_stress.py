"""Schedule fatigue xG stress is a hypothetical scenario, not learned coefficients."""
import copy
import math
import unittest

from m100_schedule_fatigue_stress import audit_fatigue_stress
from m100_engine import analyze
from test_m100_engine import envelope


def schedule_audit(home=48, away=None, *, exact=True):
    def entry(side, rest):
        if rest is None:
            return {"team_id": side, "latest_finish_evidence_semantics": "NO_PRIOR_MATCH_OBSERVED",
                    "rest_hours_since_last_known_full_time": None,
                    "rest_seconds_since_last_known_full_time": None,
                    "short_rest_under_72h_evaluable": False,
                    "short_rest_under_72h_observed": False}
        return {"team_id": side, "latest_finish_evidence_semantics": (
                    "DECLARED_EXACT_FINISH" if exact else "FULL_TIME_OBSERVED_BY_RECEIPT_ONLY"),
                "rest_hours_since_last_known_full_time": rest if exact else None,
                "rest_seconds_since_last_known_full_time": rest * 3600 if exact else None,
                "short_rest_under_72h_evaluable": bool(exact),
                "short_rest_under_72h_observed": bool(exact and rest < 72)}
    return {"status": "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE",
            "issues": [], "source_authentication_verified": False,
            "complete_schedule_coverage_verified": False,
            "rest_or_congestion_weight_applied": False,
            "probability_adjustment_applied": False,
            "home": entry("h", home), "away": entry("a", away)}


def archive_row(team_id="h-id", *, complete=True):
    row = {"match_id": "rest-01", "home_team_id": team_id,
           "away_team_id": "other", "competition_id": "cup",
           "kickoff_utc": "2026-10-22T00:00:00Z",
           "finished_at_utc": "2026-10-22T02:00:00Z",
           "available_at_utc": "2026-10-22T03:00:00Z",
           "completed": True, "source_url": "https://example.org/schedule",
           "source_body_sha256": "a" * 64}
    if not complete:
        row.pop("finished_at_utc")
        row["completed_observed_at_utc"] = "2026-10-22T09:00:00Z"
        row["available_at_utc"] = "2026-10-22T09:00:00Z"
    return row


class FatigueStressTests(unittest.TestCase):
    def test_evidence_triggers_only_one_side_no_weight_change(self):
        evidence = schedule_audit()
        before = copy.deepcopy(evidence)
        outcome = audit_fatigue_stress(evidence, 1.4, 1.1)
        self.assertEqual(evidence, before)
        self.assertEqual(outcome["rest_evidence_sides"], ["home"])
        self.assertEqual(len(outcome["scenarios"]), 5)
        self.assertFalse(outcome["model_weights_modified"])
        self.assertFalse(outcome["probabilities_replaced"])
        self.assertFalse(outcome["production_ready"])
        self.assertEqual(outcome["selection_recommendation"], "NO_CALL")

    def test_scenario_goals_1x2_ou_and_quarter_handicap_mass(self):
        outcome = audit_fatigue_stress(schedule_audit(home=48, away=45), 1.4, 1.1)
        self.assertEqual(len(outcome["scenarios"]), 9)
        self.assertTrue(outcome["one_factor_at_a_time_not_stacked"])
        for scenario in outcome["scenarios"].values():
            self.assertAlmostEqual(sum(scenario["probabilities_1x2"].values()), 1, places=5)
            self.assertEqual(set(scenario["probabilities_events"]),
                             {"over_2_5", "over_3_5", "both_score"})
            self.assertEqual(set(scenario["theoretical_settlements"]["totals"]),
                             {"2.5", "3.5"})
            self.assertEqual(set(scenario["theoretical_settlements"]["home_handicap"]),
                             {"-0.25", "0.0", "0.25"})

    def test_separate_attack_and_defence_sensitivity_not_double_counted(self):
        scenarios = audit_fatigue_stress(schedule_audit(), 1.4, 1.1)["scenarios"]
        base = scenarios["baseline"]["probabilities_events"]["over_2_5"]
        self.assertLess(scenarios["home_attack_minus_5pct"]
                        ["probabilities_events"]["over_2_5"], base)
        self.assertGreater(scenarios["home_opponent_attack_plus_5pct"]
                           ["probabilities_events"]["over_2_5"], base)
        self.assertLess(scenarios["home_attack_minus_10pct"]
                        ["probabilities_events"]["over_2_5"],
                        scenarios["home_attack_minus_5pct"]["probabilities_events"]["over_2_5"])

    def test_only_evaluated_exact_short_rest_triggered(self):
        self.assertEqual(audit_fatigue_stress(
            schedule_audit(home=72, away=None), 1.4, 1.1)["scenarios"], {})
        self.assertEqual(audit_fatigue_stress(
            schedule_audit(home=24, exact=False), 1.4, 1.1)["scenarios"], {})
        self.assertEqual(audit_fatigue_stress(
            schedule_audit(home=None), 1.4, 1.1)["scenarios"], {})
        outcome = audit_fatigue_stress(schedule_audit(home=80, away=48), 1.4, 1.1)
        self.assertEqual(outcome["rest_evidence_sides"], ["away"])

    def test_missing_fatigue_inputs_skip_dimension_not_match(self):
        for bad in (None, False, float("nan"), -1, 9):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                audit_fatigue_stress(schedule_audit(), bad, 1.1)
        for variant in (None, "", "x" * 81):
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                audit_fatigue_stress(schedule_audit(), 1.4, 1.1, variant=variant)
        audit = schedule_audit()
        audit["status"] = "REJECT"
        self.assertFalse(audit_fatigue_stress(audit, 1.4, 1.1)["scenarios"])

    def test_integer_cannot_masquerade_as_evidence_boolean(self):
        for field in ("short_rest_under_72h_evaluable", "short_rest_under_72h_observed"):
            audit = schedule_audit()
            audit["home"][field] = 1
            with self.subTest(field=field):
                out = audit_fatigue_stress(audit, 1.4, 1.1)
                self.assertEqual(out["scenarios"], {})
                self.assertFalse(out["production_ready"])

    def test_model_engine_short_rest_is_descriptive_only(self):
        case = envelope()
        case["analysis_at_utc"] = "2026-10-23T12:00:00Z"
        baseline = analyze(case)
        case["schedule_history"] = [archive_row()]
        result = analyze(case)
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertEqual(result["research_forecast"], baseline["research_forecast"])
        self.assertEqual(result["market_comparison"], baseline["market_comparison"])
        self.assertEqual(result["direction"], "NO_CALL")
        self.assertFalse(result["production_ready"])
        stress = result["schedule_fatigue_stress_audit"]
        self.assertEqual(stress["rest_evidence_sides"], ["home"])
        self.assertEqual(len(stress["scenarios"]), 5)
        self.assertFalse(stress["probabilities_replaced"])

    def test_receipt_only_and_invalid_schedule_still_allow_match_analysis(self):
        case = envelope()
        case["analysis_at_utc"] = "2026-10-23T12:00:00Z"
        case["schedule_history"] = [archive_row(complete=False)]
        first = analyze(case)
        self.assertEqual(first["status"], "RESEARCH_ANALYZED")
        self.assertEqual(first["schedule_fatigue_stress_audit"]["scenarios"], {})
        case["schedule_history"][0]["source_body_sha256"] = "not-a-hash"
        second = analyze(case)
        self.assertEqual(second["status"], "RESEARCH_ANALYZED")
        self.assertFalse(second["schedule_fatigue_stress_audit"]["scenarios"])
        self.assertFalse(second["production_ready"])

    def test_strict_72h_boundary_propagates_to_stress_without_rounding(self):
        from m100_schedule_congestion import audit_schedule_congestion
        target = {"match_id": "fixture", "home_team_id": "h",
                  "away_team_id": "a", "kickoff_utc": "2026-11-06T20:00:00Z"}
        row = archive_row("h")
        row["kickoff_utc"] = "2026-11-03T18:00:00Z"
        row["finished_at_utc"] = "2026-11-03T20:00:01Z"
        row["available_at_utc"] = "2026-11-03T20:01:00Z"
        short = audit_schedule_congestion(
            target, [row], analysis_at_utc="2026-11-05T21:00:00Z")
        self.assertEqual(short["home"]["rest_hours_since_last_known_full_time"], 72.0)
        self.assertEqual(len(audit_fatigue_stress(short, 1.4, 1.1)["scenarios"]), 5)
        row["finished_at_utc"] = "2026-11-03T19:59:59Z"
        long = audit_schedule_congestion(
            target, [row], analysis_at_utc="2026-11-05T21:00:00Z")
        self.assertEqual(len(audit_fatigue_stress(long, 1.4, 1.1)["scenarios"]), 0)

    def test_fail_closed_on_inconsistent_exact_clock_or_flags(self):
        original = schedule_audit()
        changes = [
            ("rest_seconds_since_last_known_full_time", None),
            ("rest_seconds_since_last_known_full_time", 288000),
            ("rest_seconds_since_last_known_full_time", False),
            ("rest_seconds_since_last_known_full_time", float("nan")),
            ("short_rest_under_72h_observed", False),
        ]
        for field, value in changes:
            audit = copy.deepcopy(original)
            audit["home"][field] = value
            with self.subTest(field=field, value=value):
                self.assertEqual(audit_fatigue_stress(
                    audit, 1.4, 1.1)["scenarios"], {})

    def test_blocked_match_never_revived_by_schedule(self):
        case = envelope()
        case["history"] = []
        case["schedule_history"] = [archive_row()]
        output = analyze(case)
        self.assertEqual(output["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertEqual(output["schedule_fatigue_stress_audit"]["status"],
                         "FORECAST_UNAVAILABLE")
        self.assertEqual(output["direction"], "NO_CALL")


if __name__ == "__main__":
    unittest.main()
