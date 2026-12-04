"""M100 cross-competition rest/load must not be conflated with xG or market."""
import base64
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import unittest

from schedule_load_audit import audit_schedule_load
from m100_engine import analyze
from test_m100_engine import envelope

TARGET = {"match_id": "target", "home_team": "Home", "away_team": "Away",
          "kickoff_utc": "2026-10-24T14:00:00Z"}
CUTOFF = "2026-10-21T10:00:00Z"


def fixture(mid, home, away, kickoff, competition="Domestic League",
            **changes):
    started = datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
    ended = started + timedelta(hours=2)
    observed = ended + timedelta(minutes=12)
    retrieved = ended + timedelta(minutes=17)
    row = {
        "match_id": mid, "capture_id": mid + "-capture",
        "competition": competition,
        "kickoff_utc": started.isoformat().replace("+00:00", "Z"),
        "ended_at_utc": ended.isoformat().replace("+00:00", "Z"),
        "home_team": home, "away_team": away, "completed": True,
        "provider_id": "provider-a", "upstream_group": "source-a",
        "source_url": "https://example.org/fixtures/" + mid,
        "observed_at_utc": observed.isoformat().replace("+00:00", "Z"),
        "retrieved_at_utc": retrieved.isoformat().replace("+00:00", "Z"),
    }
    row.update(changes)
    body = {k: v for k, v in row.items() if k not in ("capture_id", "source_body_sha256")}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    row["source_body_sha256"] = hashlib.sha256(raw).hexdigest()
    return row, base64.b64encode(raw).decode("ascii")


def fixture_bundle():
    sample = [
        fixture("league-h", "Home", "Other1", "2026-10-20T01:00:00Z"),
        fixture("league-a", "Other2", "Away", "2026-10-19T14:00:00Z"),
        fixture("cup-h", "Other3", "Home", "2026-10-17T12:00:00Z", "Cup"),
        fixture("intl-a", "Away", "Other4", "2026-10-16T12:00:00Z", "International"),
    ]
    return [row for row, _ in sample], {row["capture_id"]: raw for row, raw in sample}


def examine(fixtures=None, raw_bodies=None, **params):
    rows, bodies = fixture_bundle()
    return audit_schedule_load(
        TARGET, rows if fixtures is None else fixtures,
        raw_bodies=bodies if raw_bodies is None else raw_bodies,
        analysis_at_utc=CUTOFF, **params)


class ScheduleRestTests(unittest.TestCase):
    def test_completed_cross_competition_schedule_has_declared_provenance_only(self):
        result = examine()
        self.assertEqual(result["status"], "OBSERVED_MULTICOMP_REST_DIAGNOSTIC_NOT_AUTHENTICATED")
        self.assertTrue(result["eligible"])
        self.assertEqual(result["source_capture_count"], 4)
        self.assertFalse(result["fixture_completeness_authenticated"])
        self.assertFalse(result["source_identity_authenticated"])
        self.assertEqual(result["feature_weight_applied"], 0.0)
        self.assertFalse(result["lineup_analysis_applied"])
        self.assertFalse(result["production_ready"])
        self.assertEqual(result["teams"]["Home"]["observed_competitions"], ["Cup", "Domestic League"])
        self.assertEqual(result["teams"]["Away"]["observed_competitions"], ["Domestic League", "International"])

    def test_rest_is_upper_bound_not_a_fabricated_exact_rest(self):
        result = examine()
        self.assertAlmostEqual(
            result["teams"]["Home"]["hours_since_last_observed_final_whistle_upper_bound"], 107)
        self.assertAlmostEqual(
            result["teams"]["Away"]["hours_since_last_observed_final_whistle_upper_bound"], 118)
        self.assertTrue(result["rest_and_fixture_counts_are_observed_only"])

    def test_seven_and_fourteen_day_fixture_counts(self):
        result = examine()
        self.assertEqual(result["teams"]["Home"]["observed_fixtures_lower_bound"]["7d"], 1)
        self.assertEqual(result["teams"]["Home"]["observed_fixtures_lower_bound"]["14d"], 2)
        self.assertEqual(result["teams"]["Away"]["observed_fixtures_lower_bound"]["7d"], 1)
        self.assertEqual(result["teams"]["Away"]["observed_fixtures_lower_bound"]["14d"], 2)
        self.assertEqual(result["teams"]["Home"]["observed_consecutive_away_lower_bound"], 0)
        self.assertEqual(result["teams"]["Away"]["observed_consecutive_away_lower_bound"], 1)

    def test_unknown_schedule_is_insufficient_not_an_assumed_empty_schedule(self):
        result = examine(fixtures=[], raw_bodies={})
        self.assertEqual(result["status"], "INSUFFICIENT_DATA")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["teams"], {})
        self.assertEqual(result["feature_weight_applied"], 0)

    def test_only_one_team_has_history_is_insufficient(self):
        rows, bodies = fixture_bundle()
        sample = [r for r in rows if "Away" not in (r["home_team"], r["away_team"])]
        sample_bodies = {r["capture_id"]: bodies[r["capture_id"]] for r in sample}
        result = examine(fixtures=sample, raw_bodies=sample_bodies)
        self.assertEqual(result["status"], "INSUFFICIENT_DATA")
        self.assertFalse(result["eligible"])

    def test_missing_archived_body_blocks_everything(self):
        rows, bodies = fixture_bundle()
        del bodies["league-h-capture"]
        self.assertEqual(examine(fixtures=rows, raw_bodies=bodies)["status"], "BLOCKED")

    def test_tampered_body_hash_blocks(self):
        rows, bodies = fixture_bundle()
        bodies["league-h-capture"] = base64.b64encode(b'{"completed":true}').decode()
        r = examine(fixtures=rows, raw_bodies=bodies)
        self.assertFalse(r["eligible"])
        self.assertEqual(r["teams"], {})

    def test_changed_row_identity_cannot_match_archived_bytes(self):
        rows, bodies = fixture_bundle()
        rows[0]["home_team"] = "PretendTeam"
        self.assertEqual(examine(fixtures=rows, raw_bodies=bodies)["status"], "BLOCKED")

    def test_unrelated_fixture_rejected_instead_of_changing_load(self):
        rows, bodies = fixture_bundle()
        row, raw = fixture("unrelated", "Other5", "Other6", "2026-10-20T03:00:00Z")
        rows.append(row)
        bodies[row["capture_id"]] = raw
        result = examine(fixtures=rows, raw_bodies=bodies)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["teams"], {})

    def test_post_cutoff_final_cannot_enter_prematch_load(self):
        rows, bodies = fixture_bundle()
        future, raw = fixture("post-cutoff", "Home", "Other", "2026-10-22T02:00:00Z")
        rows.append(future)
        bodies[future["capture_id"]] = raw
        self.assertEqual(examine(fixtures=rows, raw_bodies=bodies)["status"], "BLOCKED")

    def test_raw_completed_integer_cannot_impersonate_boolean(self):
        rows, bodies = fixture_bundle()
        decoded = json.loads(base64.b64decode(bodies[rows[0]["capture_id"]]))
        decoded["completed"] = 1
        payload = json.dumps(decoded, sort_keys=True, separators=(",", ":")).encode("utf-8")
        rows[0]["source_body_sha256"] = hashlib.sha256(payload).hexdigest()
        bodies[rows[0]["capture_id"]] = base64.b64encode(payload).decode("ascii")
        self.assertEqual(examine(fixtures=rows, raw_bodies=bodies)["status"], "BLOCKED")

    def test_unfinished_fixture_rejected(self):
        rows, bodies = fixture_bundle()
        rows[0]["completed"] = False
        self.assertEqual(examine(fixtures=rows, raw_bodies=bodies)["status"], "BLOCKED")

    def test_conflicting_duplicate_fixture_and_capture_rejected(self):
        rows, bodies = fixture_bundle()
        rows.append(copy.deepcopy(rows[0]))
        self.assertEqual(examine(fixtures=rows, raw_bodies=bodies)["status"], "BLOCKED")

    def test_false_same_competition_field_cannot_pass(self):
        rows, bodies = fixture_bundle()
        rows[-1]["competition"] = "Domestic League"
        self.assertEqual(examine(fixtures=rows, raw_bodies=bodies)["status"], "BLOCKED")

    def test_extra_unreferenced_body_blocks(self):
        rows, bodies = fixture_bundle()
        bodies["fake-capture"] = base64.b64encode(b"{}").decode()
        self.assertEqual(examine(fixtures=rows, raw_bodies=bodies)["status"], "BLOCKED")

    def test_no_claimed_exact_rest_without_verified_schedule_completeness(self):
        x = examine()
        self.assertFalse(x["fixture_completeness_authenticated"])
        self.assertTrue(x["rest_and_fixture_counts_are_observed_only"])
        for team in ("Home", "Away"):
            self.assertNotIn("actual_rest_hours", x["teams"][team])
            self.assertEqual(x["teams"][team]["data_window_completeness"], "NOT_AUTHENTICATED")

    def test_engine_never_applies_schedule_load_as_new_weight(self):
        base = envelope()
        before = analyze(base)
        with_schedule = copy.deepcopy(base)
        rows, bodies = fixture_bundle()
        with_schedule["schedule_evidence"] = {
            "fixtures": rows, "raw_bodies": bodies, "max_history_days": 30}
        actual = analyze(with_schedule)
        self.assertEqual(actual["research_forecast"], before["research_forecast"])
        self.assertEqual(actual["market_comparison"], before["market_comparison"])
        self.assertEqual(actual["direction"], before["direction"])
        self.assertEqual(actual["schedule_load_audit"]["status"],
                         "OBSERVED_MULTICOMP_REST_DIAGNOSTIC_NOT_AUTHENTICATED")
        self.assertFalse(actual["schedule_evidence_changes_forecast"])
        self.assertFalse(actual["production_ready"])
        self.assertEqual(with_schedule["schedule_evidence"]["fixtures"], rows)

    def test_invalid_schedule_step_does_not_cancel_match(self):
        base = envelope()
        base["schedule_evidence"] = {"fixtures": [], "raw_bodies": {}}
        actual = analyze(base)
        self.assertEqual(actual["status"], "RESEARCH_ANALYZED")
        self.assertEqual(actual["schedule_load_audit"]["status"], "INSUFFICIENT_DATA")
        self.assertFalse(actual["production_ready"])

    def test_incorrect_schedule_payload_does_not_change_xg(self):
        base = envelope()
        first = analyze(base)
        base["schedule_evidence"] = "bad user data"
        next_result = analyze(base)
        self.assertEqual(next_result["schedule_load_audit"]["status"], "BLOCKED")
        self.assertEqual(next_result["research_forecast"], first["research_forecast"])


if __name__ == "__main__":
    unittest.main()
