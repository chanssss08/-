"""Source-bound schedule extraction tests: never manufacture final-whistle times."""
import copy
import hashlib
import json
from pathlib import Path
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
import unittest

from scripts.extract_espn_completed_schedule import extract_captures


TARGET = {"match_id": "espn:eng.1:9000", "team_id_namespace": "espn",
          "home_team_id": "123", "away_team_id": "987",
          "kickoff_utc": "2026-11-06T20:00:00Z"}
ASOF = "2026-11-05T21:00:00Z"


def full_time(mid="100", kickoff="2026-11-03T18:00:00Z",
              home="123", away="456", *, complete=True):
    status = {"type": {"completed": complete,
                       "state": "post" if complete else "pre",
                       "name": "STATUS_FULL_TIME" if complete else "STATUS_SCHEDULED"},
              "period": 2 if complete else 0}
    comp = {
        "id": mid, "date": kickoff, "timeValid": True,
        "status": copy.deepcopy(status),
        "competitors": [
            {"id": home, "homeAway": "home", "team": {"id": home}},
            {"id": away, "homeAway": "away", "team": {"id": away}},
        ],
    }
    return {"id": mid, "date": kickoff, "competitions": [comp],
            "status": status}


def capture(root, league, day, events, *, retrieval="2026-11-05T19:00:00Z",
            name=None):
    directory = Path(root) / (name or f"espn-{league}-{day}")
    directory.mkdir()
    body = json.dumps({"leagues": [{"slug": league}], "events": events},
                      separators=(",", ":")).encode("utf-8")
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard?dates={day}"
    receipt = {
        "schema_version": 1, "status": "RAW_CAPTURE_ONLY",
        "request_url": url, "response_url": url,
        "http_status": 200, "body_file": "response.bin",
        "provider_id": "espn-" + league,
        "request_started_at_utc": (datetime.fromisoformat(retrieval.replace("Z", "+00:00"))
                                   - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "retrieved_at_utc": retrieval,
        "body_bytes": len(body), "body_sha256": hashlib.sha256(body).hexdigest(),
    }
    (directory / "response.bin").write_bytes(body)
    (directory / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    return directory


class ESPNCompletedScheduleTests(unittest.TestCase):
    def test_genuine_raw_bytes_cross_competition_without_fake_finish(self):
        with TemporaryDirectory() as root:
            a = capture(root, "eng.1", "20261103", [
                full_time("101", "2026-11-03T18:00:00Z", "123", "456"),
                full_time("102", "2026-11-03T18:00:00Z", "555", "556")])
            b = capture(root, "uefa.europa", "20261104", [
                full_time("201", "2026-11-04T18:00:00Z", "777", "123")])
            result = extract_captures([a, b], TARGET, analysis_at_utc=ASOF)
        self.assertEqual(result["status"], "ESPN_RAW_COMPLETION_OBSERVATIONS_ONLY")
        self.assertEqual(result["captures_read"], 2)
        self.assertEqual(result["completed_relevant_fixtures"], 2)
        self.assertEqual(len(result["schedule_history"]), 2)
        self.assertTrue(all("finished_at_utc" not in x for x in result["schedule_history"]))
        summary = result["schedule_congestion_audit"]
        self.assertEqual(summary["status"], "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE")
        self.assertEqual(summary["home"]["observed_completed_matches"], 2)
        self.assertEqual(summary["home"]["consecutive_away_matches_in_supplied_history"], 1)
        self.assertEqual(summary["home"]["rest_hours_lower_bound_since_last_known_completion"], 25.0)
        self.assertEqual(summary["home"]["latest_finish_evidence_semantics"],
                         "FULL_TIME_OBSERVED_BY_RECEIPT_ONLY")
        self.assertIsNone(summary["home"]["rest_hours_since_last_known_full_time"])
        self.assertFalse(summary["home"]["short_rest_under_72h_evaluable"])
        self.assertFalse(result["exact_final_whistle_times_available"])
        self.assertFalse(result["model_training_or_weight_change_authorized"])

    def test_missing_actual_history_is_not_positive_rest_evidence(self):
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103",
                        [full_time("111", home="555", away="556")])
            result = extract_captures([p], TARGET, analysis_at_utc=ASOF)
        self.assertEqual(result["completed_relevant_fixtures"], 0)
        self.assertIsNone(result["schedule_congestion_audit"]["home"]["rest_hours_since_last_known_full_time"])
        self.assertFalse(result["schedule_congestion_audit"]["complete_schedule_coverage_verified"])

    def test_original_bytes_tampering_is_rejected(self):
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103", [full_time()])
            (p / "response.bin").write_bytes(b'{"tampered":true}')
            with self.assertRaisesRegex(ValueError, "integrity_failure"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)

    def test_late_capture_not_backdated_to_past_cutoff(self):
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103", [full_time()],
                        retrieval="2026-11-06T11:00:00Z")
            with self.assertRaisesRegex(ValueError, "capture_not_available"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)

    def test_fulltime_requires_explicit_90minute_regulation(self):
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103", [
                full_time("101", complete=False)])
            result = extract_captures([p], TARGET, analysis_at_utc=ASOF)
            self.assertEqual(result["completed_relevant_fixtures"], 0)
        with TemporaryDirectory() as root:
            game = full_time()
            game["status"]["period"] = 3
            p = capture(root, "eng.1", "20261103", [game])
            with self.assertRaisesRegex(ValueError, "ambiguous_or_nonregulation"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)
        with TemporaryDirectory() as root:
            game = full_time()
            game["competitions"][0]["competitors"][0]["shootout"] = True
            p = capture(root, "eng.1", "20261103", [game])
            with self.assertRaisesRegex(ValueError, "shootout"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)

    def test_scheduled_target_on_same_scoreboard_is_skipped_not_leaked(self):
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261106", [
                full_time("9000", "2026-11-06T20:00:00Z",
                          "123", "987", complete=False),
                full_time("100", "2026-11-05T17:00:00Z", "123", "456")])
            result = extract_captures([p], TARGET, analysis_at_utc=ASOF)
        self.assertEqual(result["completed_relevant_fixtures"], 1)
        self.assertEqual(result["schedule_history"][0]["match_id"],
                         "espn:eng.1:100")

    def test_no_future_match_or_target_result_injected(self):
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103",
                        [full_time("9000")])
            with self.assertRaisesRegex(ValueError, "target_match"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103",
                        [full_time("77", "2026-11-06T19:00:00Z")])
            with self.assertRaisesRegex(ValueError, "invalid_historical"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)

    def test_completed_fixture_cannot_be_borrowed_from_unrelated_scoreboard_day(self):
        with TemporaryDirectory() as root:
            game = full_time("77", "2026-11-02T18:00:00Z", "123", "456")
            p = capture(root, "eng.1", "20261105", [game])
            with self.assertRaisesRegex(ValueError, "invalid_historical_fixture_kickoff"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)

    def test_duplicate_views_earliest_observation_and_conflict(self):
        with TemporaryDirectory() as root:
            game = full_time()
            p = capture(root, "eng.1", "20261103", [game],
                        retrieval="2026-11-05T18:30:00Z", name="earlier")
            q = capture(root, "eng.1", "20261103", [game],
                        retrieval="2026-11-05T19:00:00Z", name="later")
            result = extract_captures([q, p], TARGET, analysis_at_utc=ASOF)
            self.assertEqual(result["completed_relevant_fixtures"], 1)
            self.assertEqual(result["schedule_history"][0]["completed_observed_at_utc"],
                             "2026-11-05T18:30:00Z")
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103", [full_time()],
                        name="first")
            q = capture(root, "eng.1", "20261103", [
                full_time(home="123", away="654")], name="conflict")
            with self.assertRaisesRegex(ValueError, "identity_conflicts"):
                extract_captures([p, q], TARGET, analysis_at_utc=ASOF)

    def test_malformed_provider_id_and_team_namespace_block(self):
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103", [full_time()])
            receipt = json.loads((p / "receipt.json").read_text())
            receipt["provider_id"] = "unrelated"
            (p / "receipt.json").write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, "provider_identity"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261103", [full_time()])
            with self.assertRaisesRegex(ValueError, "target_requires_espn"):
                extract_captures([p], {**TARGET, "team_id_namespace": "understat"},
                                 analysis_at_utc=ASOF)

    def test_impossible_scoreboard_fulltime_under_90_minutes(self):
        with TemporaryDirectory() as root:
            p = capture(root, "eng.1", "20261105",
                        [full_time("21", "2026-11-05T18:30:00Z")],
                        retrieval="2026-11-05T19:00:00Z")
            with self.assertRaisesRegex(ValueError, "invalid_historical_fixture_kickoff"):
                extract_captures([p], TARGET, analysis_at_utc=ASOF)


if __name__ == "__main__":
    unittest.main()
