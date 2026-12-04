"""P1.8 prospective source-backlog audit: synthetic data contract only."""
import copy
import math
import unittest

from scripts.m100_p18_forward_backlog_gate import audit

NOW = "2026-11-10T10:10:00Z"
SHA0 = "a"*64
SHA1 = "b"*64


def base():
    registry = {"status": "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY",
                "production_ready": False, "runs": [
        {"run_id": "11", "index_sha256": SHA0,
         "analysis_run_started_at_utc": "2026-10-23T15:00:00Z",
         "frozen_match_count": 3,
         "frozen_match_ids": ["espn:eng.1:1", "espn:eng.1:2", "espn:esp.1:3"],
         "production_ready": False, "source_history_verified": False},
        {"run_id": "12", "index_sha256": SHA1,
         "analysis_run_started_at_utc": "2026-11-01T10:00:00Z",
         "frozen_match_count": 2,
         "frozen_match_ids": ["espn:eng.1:2", "espn:ita.1:4"],
         "production_ready": False, "source_history_verified": False},
    ]}
    life = {"status": "FORWARD_SCOREBOARD_LIFECYCLE_RESEARCH_UNAUTHENTICATED",
            "evaluated_at_utc": "2026-10-25T06:00:00Z",
            "production_ready": False, "official_m100_accuracy_authorized": False,
            "registered_distinct_fixtures": 3, "selected_distinct_fixtures": 3,
            "internally_scored_fixtures": 1, "unresolved_selected_fixtures": 2,
            "lifecycle_counts": {"INTERNALLY_SCORED_UNAUTHENTICATED": 1, "NOT_KICKED_OFF": 2},
            "selected_earliest_owner_runs": ["11"],
            "fixtures": [
                {"match_id": "espn:eng.1:1", "earliest_frozen_run": "11",
                 "lifecycle": "INTERNALLY_SCORED_UNAUTHENTICATED",
                 "kickoff_utc": "2026-10-24T15:00:00Z",
                 "fulltime_evidence_recheck_not_before_utc": "2026-10-24T17:00:00Z",
                 "eligible_for_score": True, "publisher_time_authenticated": False},
                {"match_id": "espn:eng.1:2", "earliest_frozen_run": "11",
                 "lifecycle": "NOT_KICKED_OFF",
                 "kickoff_utc": "2026-10-25T14:00:00Z",
                 "fulltime_evidence_recheck_not_before_utc": "2026-10-25T16:00:00Z",
                 "eligible_for_score": False, "publisher_time_authenticated": False},
                {"match_id": "espn:esp.1:3", "earliest_frozen_run": "11",
                 "lifecycle": "NOT_KICKED_OFF",
                 "kickoff_utc": "2026-10-25T15:00:00Z",
                 "fulltime_evidence_recheck_not_before_utc": "2026-10-25T17:00:00Z",
                 "eligible_for_score": False, "publisher_time_authenticated": False},
            ]}
    cal = {"status": "INCOMPLETE_COHORT_METRICS_WITHHELD",
           "registry_unique_fixtures": 3, "internally_scored_earliest_fixtures": 1,
           "unresolved_registry_unique_fixtures": 2,
           "overall_research_metrics": None, "production_ready": False}
    health = {"status": "INCOMPLETE_PROSPECTIVE_COHORT_NO_ACCURACY",
              "all_registry_distinct_fixtures": 3,
              "research_scored_distinct_fixtures": 1,
              "unresolved_selected_distinct_fixtures": 2,
              "overall_accuracy_authorized": False, "production_ready": False}
    p = {"H": 0.6, "D": 0.25, "A": 0.15}
    first = {"status": "PERSISTED_FIRST_RESEARCH_SCORE_REFERENCES_UNAUTHENTICATED",
             "production_ready": False, "official_m100_accuracy_authorized": False,
             "cases": [{
                 "match_id": "espn:eng.1:1", "earliest_frozen_run": "11",
                 "registered_index_sha256": SHA0, "production_ready": False,
                 "source_time_authenticated": False, "publisher_authenticated": False,
                 "actual_goals": {"home": 2, "away": 1}, "actual_direction": "H",
                 "original_frozen_probabilities": p,
                 "first_recomputed_top_choice_correct": True,
                 "first_recomputed_log_loss": -math.log(0.6),
                 "first_recomputed_brier": (0.6-1)**2 + 0.25**2 + 0.15**2
             }]}
    return [registry, life, cal, health, first]


class P18SyntheticTests(unittest.TestCase):
    def test_stale_snapshot_source_queue(self):
        actual = audit(*base(), as_of_utc=NOW)
        self.assertEqual((
            actual["current_unique_earliest_frozen_fixtures"],
            actual["published_internally_scored_unauthenticated"],
            actual["due_for_new_original_scoreboard_capture"],
            actual["untracked_in_old_lifecycle_need_original_freeze"]), (4, 1, 2, 1))
        self.assertTrue(actual["stale_lifecycle_snapshot"])
        self.assertFalse(actual["production_ready"])
        self.assertTrue(actual["aggregate_accuracy_withheld"])
        self.assertEqual(actual["untracked_original_freezes"][0]["earliest_frozen_run"], "12")
        self.assertIsNone(actual["untracked_original_freezes"][0]["kickoff_utc"])

    def test_future_clock_not_recheckable(self):
        report = audit(*base(), as_of_utc="2026-10-25T16:30:00Z")
        self.assertEqual(report["due_for_new_original_scoreboard_capture"], 1)
        self.assertEqual(report["not_yet_past_two_hour_guard"], 1)

    def test_wrong_original_owner_rejected(self):
        data = base()
        data[1]["fixtures"][1]["earliest_frozen_run"] = "12"
        with self.assertRaisesRegex(ValueError, "identity_or_owner"):
            audit(*data, as_of_utc=NOW)

    def test_duplicate_registry_run_rejected(self):
        data = base()
        data[0]["runs"].append(copy.deepcopy(data[0]["runs"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate_or_promoted"):
            audit(*data, as_of_utc=NOW)

    def test_actual_score_relabel_rejected(self):
        data = base()
        data[4]["cases"][0]["actual_direction"] = "A"
        with self.assertRaisesRegex(ValueError, "score_arithmetic"):
            audit(*data, as_of_utc=NOW)

    def test_changed_frozen_probability_rejected(self):
        data = base()
        data[4]["cases"][0]["original_frozen_probabilities"]["D"] = 0.27
        with self.assertRaisesRegex(ValueError, "mass"):
            audit(*data, as_of_utc=NOW)

    def test_missing_first_case_rejected(self):
        data = base()
        data[4]["cases"].clear()
        with self.assertRaisesRegex(ValueError, "first_research_score_set"):
            audit(*data, as_of_utc=NOW)

    def test_audit_before_snapshot_rejected(self):
        with self.assertRaisesRegex(ValueError, "audit_asof_before"):
            audit(*base(), as_of_utc="2026-10-24T01:00:00Z")

    def test_improperly_published_partial_accuracy_rejected(self):
        data = base()
        data[2]["overall_research_metrics"] = {"accuracy": 0.99}
        with self.assertRaisesRegex(ValueError, "snapshot_conflict"):
            audit(*data, as_of_utc=NOW)

    def test_old_not_started_stays_unverified_and_inputs_unchanged(self):
        data = base()
        before = copy.deepcopy(data)
        report = audit(*data, as_of_utc=NOW)
        self.assertEqual(data, before)
        self.assertEqual(report["due_rechecks"][0]["old_lifecycle"], "NOT_KICKED_OFF")
        self.assertFalse(report["due_rechecks"][0]["original_scoreboard_bytes_verified_in_this_audit"])


if __name__ == "__main__":
    unittest.main()
