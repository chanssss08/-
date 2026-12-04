"""Cross-competition fatigue diagnostics remain source-bound and non-predictive."""
import copy
import unittest

from m100_schedule_congestion import audit_schedule_congestion
from m100_engine import analyze
from test_m100_engine import envelope

TARGET = {"match_id": "future1", "home_team_id": "h",
          "away_team_id": "a", "kickoff_utc": "2026-11-06T20:00:00+00:00"}
ASOF = "2026-11-05T21:00:00Z"


def schedule_row(mid, day, home, away, competition="league"):
    return {
        "match_id": mid, "home_team_id": home, "away_team_id": away,
        "competition_id": competition,
        "kickoff_utc": f"2026-11-{day}T18:00:00Z",
        "finished_at_utc": f"2026-11-{day}T19:55:00Z",
        "available_at_utc": f"2026-11-{day}T20:02:00Z",
        "completed": True, "source_url": "https://example.org/fixtures",
        "source_body_sha256": "f" * 64,
    }


class ScheduleCongestionAuditTests(unittest.TestCase):
    def test_cross_competition_rest_and_away_streak(self):
        rows = [schedule_row("m1", "01", "h", "x"),
                schedule_row("m2", "03", "x", "h", "cup"),
                schedule_row("m3", "04", "a", "y", "cup"),
                schedule_row("m4", "05", "x", "h", "international")]
        x = audit_schedule_congestion(TARGET, rows, analysis_at_utc=ASOF)
        self.assertEqual(x["status"], "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE")
        self.assertEqual(x["home"]["matches_within_7_days"], 3)
        self.assertEqual(x["away"]["matches_within_7_days"], 1)
        self.assertEqual(x["home"]["consecutive_away_matches_in_supplied_history"], 2)
        self.assertEqual(x["home"]["rest_hours_since_last_known_full_time"], 24.08)
        self.assertTrue(x["home"]["short_rest_under_72h_observed"])
        self.assertFalse(x["probability_adjustment_applied"])
        self.assertFalse(x["complete_schedule_coverage_verified"])
        self.assertEqual(audit_schedule_congestion(
            TARGET, list(reversed(rows)), analysis_at_utc=ASOF)["history_input_sha256"],
            x["history_input_sha256"])

    def test_observed_fulltime_is_only_a_lower_bound_on_rest(self):
        row = schedule_row("captured", "03", "h", "x", "cup")
        row.pop("finished_at_utc")
        row["completed_observed_at_utc"] = "2026-11-05T19:00:00Z"
        row["available_at_utc"] = "2026-11-05T19:00:00Z"
        x = audit_schedule_congestion(TARGET, [row], analysis_at_utc=ASOF)
        self.assertEqual(x["status"], "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE")
        self.assertIsNone(x["home"]["rest_hours_since_last_known_full_time"])
        self.assertEqual(x["home"]["rest_hours_lower_bound_since_last_known_completion"], 25.0)
        self.assertEqual(x["home"]["latest_finish_evidence_semantics"],
                         "FULL_TIME_OBSERVED_BY_RECEIPT_ONLY")
        self.assertFalse(x["home"]["short_rest_under_72h_evaluable"])
        self.assertFalse(x["home"]["short_rest_under_72h_observed"])

    def test_observed_completion_must_precede_cutoff(self):
        row = schedule_row("captured", "03", "h", "x")
        row.pop("finished_at_utc")
        row["completed_observed_at_utc"] = "2026-11-05T22:00:00Z"
        row["available_at_utc"] = "2026-11-05T22:00:00Z"
        self.assertEqual(audit_schedule_congestion(
            TARGET, [row], analysis_at_utc=ASOF)["status"], "REJECT")

    def test_cross_competition_flag_requires_real_relevant_evidence(self):
        one_league = schedule_row("league-1", "03", "h", "x", "league")
        target = {**TARGET, "competition_id": "league"}
        same = audit_schedule_congestion(target, [one_league], analysis_at_utc=ASOF)
        self.assertFalse(same["cross_competition_included"])
        self.assertEqual(same["source_competitions_observed_for_target_teams"], ["league"])
        second = schedule_row("cup-1", "04", "a", "x", "cup")
        mixed = audit_schedule_congestion(
            target, [one_league, second], analysis_at_utc=ASOF)
        self.assertTrue(mixed["cross_competition_included"])
        self.assertEqual(mixed["source_competitions_observed_for_target_teams"],
                         ["cup", "league"])
        unrelated = schedule_row("other-cup", "04", "x", "y", "cup")
        not_relevant = audit_schedule_congestion(
            target, [one_league, unrelated], analysis_at_utc=ASOF)
        self.assertFalse(not_relevant["cross_competition_included"])

    def test_empty_source_does_not_mean_no_fatigue(self):
        a = audit_schedule_congestion(TARGET, [], analysis_at_utc=ASOF)
        self.assertIsNone(a["home"]["rest_hours_since_last_known_full_time"])
        self.assertTrue(a["home"]["evidence_coverage_cannot_be_inferred_from_zero_matches"])
        self.assertFalse(a["complete_schedule_coverage_verified"])

    def test_invalid_rows_are_rejected_not_counted(self):
        good = schedule_row("p", "03", "h", "x")
        changes = [
            {"match_id": "future1"}, {"source_body_sha256": "invalid"},
            {"finished_at_utc": "2026-11-06T10:00:00Z"},
            {"available_at_utc": "2026-11-06T12:00:00Z"},
            {"completed": False}, {"home_team_id": "h", "away_team_id": "h"},
            {"kickoff_utc": "2026-11-07T10:00:00Z"}]
        for change in changes:
            with self.subTest(change=change):
                candidate = {**good, **change}
                self.assertEqual(audit_schedule_congestion(
                    TARGET, [candidate], analysis_at_utc=ASOF)["status"], "REJECT")
        self.assertEqual(audit_schedule_congestion(
            TARGET, [good, copy.deepcopy(good)], analysis_at_utc=ASOF)["status"],
            "REJECT")

    def test_invalid_target_and_future_cutoff(self):
        self.assertEqual(audit_schedule_congestion(
            {**TARGET, "home_team_id": "a"}, [], analysis_at_utc=ASOF)["status"], "REJECT")
        self.assertEqual(audit_schedule_congestion(
            TARGET, [], analysis_at_utc="2026-11-07T00:00:00Z")["status"], "REJECT")
        self.assertEqual(audit_schedule_congestion(
            {**TARGET, "home_team_id": None}, [], analysis_at_utc=ASOF)["status"], "REJECT")

    def test_m100_history_and_market_predictions_unchanged(self):
        data = envelope()
        baseline = analyze(data)
        extended = copy.deepcopy(data)
        extended["schedule_history"] = [
            schedule_row("m1", "01", "h-id", "other", "cup")]
        # The synthetic M100 envelope's research target is on October 24;
        # a November completed schedule row is rightly rejected.
        before = copy.deepcopy(extended)
        actual = analyze(extended)
        self.assertEqual(extended, before)
        self.assertEqual(actual["schedule_congestion_audit"]["status"], "REJECT")
        self.assertEqual(actual["research_forecast"], baseline["research_forecast"])
        self.assertEqual(actual["market_comparison"], baseline["market_comparison"])
        self.assertEqual(actual["direction"], "NO_CALL")
        self.assertFalse(actual["production_ready"])

    def test_m100_schedule_valid_with_existing_synthetic_target(self):
        data = envelope()
        target = data["target"]
        x = {
            "match_id": "schedule-1",
            "competition_id": "cup",
            "home_team_id": target["home_team_id"],
            "away_team_id": "other",
            "kickoff_utc": "2026-10-18T18:00:00Z",
            "finished_at_utc": "2026-10-18T20:00:00Z",
            "available_at_utc": "2026-10-19T01:00:00Z",
            "completed": True,
            "source_url": "https://example.org/schedule",
            "source_body_sha256": "a" * 64,
        }
        data["schedule_history"] = [x]
        result = analyze(data)
        self.assertEqual(result["schedule_congestion_audit"]["status"],
                         "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE")
        self.assertEqual(result["schedule_congestion_audit"]["home"]["observed_completed_matches"], 1)
        self.assertEqual(result["schedule_congestion_audit"]["away"]["observed_completed_matches"], 0)
        self.assertFalse(result["schedule_congestion_audit"]["rest_or_congestion_weight_applied"])
        self.assertFalse(result["production_ready"])

    def test_reject_overlapping_or_simultaneous_team_fixtures(self):
        prior = schedule_row("first", "03", "h", "x")
        collision = schedule_row("second", "03", "y", "h", "cup")
        same = audit_schedule_congestion(
            TARGET, [prior, collision], analysis_at_utc=ASOF)
        self.assertEqual(same["status"], "REJECT")
        self.assertIn("overlapping_or_simultaneous_team_fixtures:h", same["issues"])

        collision["kickoff_utc"] = "2026-11-03T19:30:00Z"
        collision["finished_at_utc"] = "2026-11-03T21:00:00Z"
        collision["available_at_utc"] = "2026-11-03T21:05:00Z"
        overlapping = audit_schedule_congestion(
            TARGET, [prior, collision], analysis_at_utc=ASOF)
        self.assertEqual(overlapping["status"], "REJECT")

        # A receipt clock is not a proven finish and must not induce
        # a false overlap with a later non-simultaneous kickoff.
        prior.pop("finished_at_utc")
        prior["completed_observed_at_utc"] = "2026-11-03T22:00:00Z"
        prior["available_at_utc"] = "2026-11-03T22:00:00Z"
        unknown = audit_schedule_congestion(
            TARGET, [prior, collision], analysis_at_utc=ASOF)
        self.assertEqual(unknown["status"],
                         "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE")

    def test_strict_short_rest_uses_unrounded_seconds(self):
        row = schedule_row("edge", "03", "h", "x")
        row["finished_at_utc"] = "2026-11-03T20:00:01Z"
        short = audit_schedule_congestion(TARGET, [row], analysis_at_utc=ASOF)
        self.assertEqual(short["home"]["rest_hours_since_last_known_full_time"], 72.0)
        self.assertEqual(short["home"]["rest_seconds_since_last_known_full_time"], 259199.0)
        self.assertTrue(short["home"]["short_rest_under_72h_observed"])
        row["finished_at_utc"] = "2026-11-03T19:59:59Z"
        long = audit_schedule_congestion(TARGET, [row], analysis_at_utc=ASOF)
        self.assertEqual(long["home"]["rest_hours_since_last_known_full_time"], 72.0)
        self.assertEqual(long["home"]["rest_seconds_since_last_known_full_time"], 259201.0)
        self.assertFalse(long["home"]["short_rest_under_72h_observed"])

    def test_blocked_forecast_never_publishes_schedule_fatigue(self):
        data = envelope()
        data["history"] = []
        data["schedule_history"] = [schedule_row("m1", "01", "h-id", "x")]
        result = analyze(data)
        self.assertEqual(result["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertEqual(result["schedule_congestion_audit"]["status"], "FORECAST_UNAVAILABLE")
        self.assertFalse(result["schedule_congestion_audit"]["probability_adjustment_applied"])


if __name__ == "__main__":
    unittest.main()
