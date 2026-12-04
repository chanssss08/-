"""M100 fixture-index guided schedule collection: shared raw receipts and NO_CALL."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.m100_batch_schedule_capture import collect_batch, select_upcoming
from scripts.capture_espn_schedule_history import capture_window
from test_capture_espn_schedule_history import provider, NOW

def future(mid, home="123", away="987", kickoff="2026-11-06T20:00:00Z"):
    return {
        "match_id": mid, "kickoff_utc": kickoff,
        "home_team": {"id": home, "name": "Home"},
        "away_team": {"id": away, "name": "Away"},
        "observations": [{
            "raw_body_sha256": "a" * 64,
            "retrieved_at_utc": "2026-11-05T18:00:00Z",
        }],
    }

def index(*rows):
    return {
        "status": "ALL_REQUESTED_SNAPSHOTS_CAPTURED_RESEARCH_ONLY",
        "production_ready": False,
        "scheduled_fixtures_observed": len(rows),
        "fixtures": list(rows),
    }

class ScheduleBatchTests(unittest.TestCase):
    def test_future_selection_is_bounded_and_stably_ordered(self):
        idx = index(
            future("espn:eng.1:101", kickoff="2026-11-07T21:00:00Z"),
            future("espn:eng.1:100"),
            future("espn:eng.1:102", kickoff="2026-11-07T21:00:00Z"))
        source = copy.deepcopy(idx)
        x = select_upcoming(idx, now=NOW, max_fixtures=2)
        self.assertEqual([t["match_id"] for t in x["targets"]],
                         ["espn:eng.1:100", "espn:eng.1:101"])
        self.assertEqual(x["eligible_total"], 3)
        self.assertTrue(x["selection_truncated"])
        self.assertEqual(idx, source)

    def test_old_index_yields_no_data_not_fake_rest(self):
        idx = index(future("espn:eng.1:99",
                           kickoff="2026-11-02T21:00:00Z"))
        result = collect_batch(idx, leagues=["eng.1"], window_days=1,
                               capture_root="unused", now_fn=lambda: NOW)
        self.assertEqual(result["status"],
                         "NO_UPCOMING_FIXTURES_WITH_ELIGIBLE_PREMATCH_LEAD")
        self.assertEqual(result["raw_sources_captured"], 0)
        self.assertEqual(result["selected_fixtures"], 0)
        self.assertFalse(result["schedule_coverage_verified"])

    def test_shared_raw_capture_across_two_real_future_fixtures(self):
        idx = index(future("espn:eng.1:100"),
                    future("espn:eng.1:101",
                           home="456", away="123",
                           kickoff="2026-11-07T20:00:00Z"))
        with TemporaryDirectory() as root:
            count = []
            def capture_once(target, **kwargs):
                count.append(target["match_id"])
                return capture_window(
                    target, capture_fn=provider(root), **kwargs)
            result = collect_batch(
                idx, leagues=["eng.1", "uefa.europa"], window_days=1,
                capture_root=root, now_fn=lambda: NOW,
                capture_window_fn=capture_once)
        self.assertEqual(count, ["espn:eng.1:100"])
        self.assertEqual(result["selected_fixtures"], 2)
        self.assertEqual(result["raw_sources_captured"], 4)
        self.assertEqual(len(result["fixtures"]), 2)
        self.assertEqual(result["fixtures"][0]["home"]["observed_completed_matches"], 2)
        self.assertIsNone(result["fixtures"][0]["home"]["rest_hours_since_last_known_full_time"])
        self.assertFalse(result["model_forecasts_updated"])
        self.assertFalse(result["schedule_coverage_verified"])
        self.assertFalse(result["production_ready"])

    def test_partial_capture_gaps_are_retained(self):
        with TemporaryDirectory() as root:
            def capture_partial(target, **kwargs):
                return capture_window(
                    target, capture_fn=provider(root, broken_league="uefa.europa"),
                    **kwargs)
            result = collect_batch(
                index(future("espn:eng.1:100")),
                leagues=["eng.1", "uefa.europa"], window_days=1,
                capture_root=root, now_fn=lambda: NOW,
                capture_window_fn=capture_partial)
        self.assertEqual(len(result["failed_raw_captures"]), 2)
        self.assertEqual(result["capture_status"],
                         "PARTIAL_CAPTURE_WITH_EXPLICIT_MISSING_SOURCES")
        self.assertEqual(result["fixtures"][0]["home"]["observed_completed_matches"], 1)
        self.assertFalse(result["schedule_coverage_verified"])

    def test_invalid_fixture_provenance_and_teams_cannot_be_selected(self):
        wrong = future("espn:eng.1:100")
        wrong["away_team"]["id"] = "123"
        x = select_upcoming(index(wrong), now=NOW)
        self.assertEqual(x["selected_count"], 0)
        self.assertIn("invalid_original_espn_team_identity", x["excluded_counts"])
        late = future("espn:eng.1:101")
        late["observations"][0]["retrieved_at_utc"] = "2026-11-07T22:00:00Z"
        x = select_upcoming(index(late), now=NOW)
        self.assertEqual(x["selected_count"], 0)
        self.assertIn("nonprematch_fixture_index_observation",
                      x["excluded_counts"])

        mixed = future("espn:eng.1:102")
        mixed["observations"].append({
            "raw_body_sha256": "b" * 64,
            "retrieved_at_utc": "2026-11-06T21:00:00Z",
        })
        y = select_upcoming(index(mixed), now=NOW)
        self.assertEqual(y["selected_count"], 0)
        self.assertIn("nonprematch_fixture_index_observation",
                      y["excluded_counts"])

    def test_reject_metadata_mismatch_and_duplicate_dates(self):
        with self.assertRaisesRegex(ValueError, "invalid_forward_fixture_index"):
            select_upcoming({"fixtures": [], "production_ready": False,
                             "scheduled_fixtures_observed": 3}, now=NOW)
        with self.assertRaisesRegex(ValueError, "invalid_selection_clock"):
            select_upcoming(index(future("espn:eng.1:100")), now=NOW,
                            max_fixtures=0)
        two = index(future("espn:eng.1:100"),
                    future("espn:eng.1:100"))
        x = select_upcoming(two, now=NOW)
        self.assertEqual(x["selected_count"], 1)
        self.assertIn("duplicate_fixture_id", x["excluded_counts"])


if __name__ == "__main__":
    unittest.main()
