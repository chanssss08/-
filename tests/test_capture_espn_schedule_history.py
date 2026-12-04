"""End-to-end offline-mocked collection: never backdate actual evidence."""
from datetime import datetime, timezone
import json
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
import unittest

from scripts.capture_espn_schedule_history import capture_window
from test_extract_espn_completed_schedule import TARGET, capture, full_time


NOW = datetime(2026, 11, 5, 21, 0, tzinfo=timezone.utc)


def provider(root, *, broken_league=None):
    def retrieve(url, capture_root, *, provider_id, upstream_group, timeout, max_bytes):
        league = provider_id[len("espn-"):]
        day = parse_qs(urlsplit(url).query)["dates"][0]
        if league == broken_league:
            raise OSError("simulated network failure")
        fixture = full_time(
            mid="222" if league == "eng.1" else "333",
            kickoff="2026-11-04T12:00:00Z" if league == "eng.1" else "2026-11-04T18:00:00Z",
            home="123" if league == "eng.1" else "456",
            away="456" if league == "eng.1" else "123")
        # Match is re-observed in separate provider dates: earliest bytes
        # are deduplicated by exact ESPN event identity.
        p = capture(root, league, day, [fixture],
                    retrieval="2026-11-05T19:00:00Z")
        return p, json.loads((p / "receipt.json").read_text())
    return retrieve


class ScheduleCollectionTests(unittest.TestCase):
    def test_real_capture_contract_with_cross_competition_replay(self):
        with TemporaryDirectory() as root:
            result = capture_window(
                TARGET, leagues=["eng.1", "uefa.europa"], window_days=1,
                capture_root=root, capture_fn=provider(root), now_fn=lambda: NOW)
        self.assertEqual(result["status"], "CAPTURED_ESPN_SCHEDULE_UNVERIFIED_COVERAGE")
        self.assertEqual(result["provider_date_requests_attempted"], 4)
        self.assertEqual(result["raw_captures_succeeded"], 4)
        self.assertEqual(result["completed_relevant_fixtures"], 2)
        self.assertEqual(result["schedule_congestion_audit"]["home"]["observed_completed_matches"], 2)
        self.assertEqual(result["schedule_congestion_audit"]["home"]["consecutive_away_matches_in_supplied_history"], 1)
        self.assertFalse(result["complete_schedule_coverage_verified"])
        self.assertFalse(result["production_ready"])

    def test_partial_capture_never_claims_full_coverage(self):
        with TemporaryDirectory() as root:
            result = capture_window(
                TARGET, leagues=["eng.1", "uefa.europa"], window_days=1,
                capture_root=root,
                capture_fn=provider(root, broken_league="uefa.europa"),
                now_fn=lambda: NOW)
        self.assertEqual(result["status"], "PARTIAL_CAPTURE_WITH_EXPLICIT_MISSING_SOURCES")
        self.assertEqual(len(result["failed_raw_captures"]), 2)
        self.assertEqual(result["completed_relevant_fixtures"], 1)
        self.assertFalse(result["complete_schedule_coverage_verified"])

    def test_future_only_and_request_limits_fail_closed(self):
        with TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError, "invalid_leagues_window"):
                capture_window(TARGET, leagues=["eng.1"] * 2,
                               window_days=1, capture_root=root,
                               now_fn=lambda: NOW)
            with self.assertRaisesRegex(ValueError, "invalid_leagues_window"):
                capture_window(TARGET, leagues=["eng.1"] * 5,
                               window_days=21, capture_root=root,
                               now_fn=lambda: NOW)
            with self.assertRaisesRegex(ValueError, "future"):
                capture_window({**TARGET, "kickoff_utc": "2026-11-05T18:00:00Z"},
                               leagues=["eng.1"], window_days=1,
                               capture_root=root, now_fn=lambda: NOW)

    def test_capture_cannot_cross_live_kickoff(self):
        calls = iter((NOW, datetime(2026, 11, 6, 21, tzinfo=timezone.utc)))
        with TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError, "crossed_target_kickoff"):
                capture_window(TARGET, leagues=["eng.1"], window_days=1,
                               capture_root=root, capture_fn=provider(root),
                               now_fn=lambda: next(calls))

    def test_all_network_failures_are_blocked_not_zero_rest(self):
        with TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError, "no_eligible_original"):
                capture_window(TARGET, leagues=["eng.1"], window_days=1,
                               capture_root=root,
                               capture_fn=provider(root, broken_league="eng.1"),
                               now_fn=lambda: NOW)


if __name__ == "__main__":
    unittest.main()
