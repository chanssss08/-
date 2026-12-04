"""Completed real source result review must be bound to old frozen predictions."""
import copy
import hashlib
import json
import tempfile
import unittest
from datetime import datetime as StdDatetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts import m100_prediction_archive as archive
from scripts import extract_espn_outcome
from scripts.m100_forward_postmatch_review import review
from scripts.m100_forward_research_freeze import run_prospective_research
from test_m100_forward_research_freeze import sample_data, index, NOW, GIT_SHA
from tests.test_espn_extraction import fixture as original_espn_fixture


class FutureClock(StdDatetime):
    @classmethod
    def now(cls, tz=None):
        return StdDatetime(2026, 10, 26, tzinfo=tz or timezone.utc)


def prepare(root):
    rows, manifest = sample_data()
    freeze_root = Path(root) / "real_freeze_artifacts"
    (freeze_root / "freezes").mkdir(parents=True)
    with patch.object(archive, "now", side_effect=[
            "2026-10-23T12:00:00Z", "2026-10-23T12:00:01Z"]):
        report = run_prospective_research(
            index(), manifest, rows, archive_root=freeze_root / "freezes",
            model_commit_sha=GIT_SHA, at_time=NOW)
    assert report["frozen_research_forecasts"] == 1, report
    report["github_run_id"] = "39982369730"
    (freeze_root / "frozen_research_index.json").write_text(json.dumps(report))
    return freeze_root


def fake_capture(*, score="2-1", score_team_id=None, completed=True, tamper=False,
                 extra_events=None):
    def fn(url, output_root, *, provider_id, upstream_group, timeout, max_bytes):
        day = url.rsplit("=", 1)[-1]
        path = Path(output_root, provider_id + "-" + day)
        path.mkdir(exist_ok=False)
        snapshot = original_espn_fixture()
        event = snapshot["events"][0]
        event["id"] = "999"
        event["date"] = "2026-10-24T15:00:00Z"
        comp = event["competitions"][0]
        comp["id"] = "999"
        comp["date"] = event["date"]
        for obj in (event, comp):
            obj["status"] = {
                "period": 2 if completed else 1,
                "type": {
                    "name": "STATUS_FULL_TIME" if completed else "STATUS_IN_PROGRESS",
                    "state": "post" if completed else "in",
                    "completed": completed,
                }
            }
        for item, iid, name, goals in zip(
                comp["competitors"], ("123", "456"), ("Home FC", "Away FC"), score.split("-")):
            item["team"]["id"] = iid
            item["id"] = iid
            item["team"]["displayName"] = name
            item["score"] = goals
        if score_team_id is not None:
            comp["competitors"][0]["team"]["id"] = score_team_id
            comp["competitors"][0]["id"] = score_team_id
        if day != "20261024":
            snapshot["events"] = []
        if extra_events is not None:
            snapshot["events"] = extra_events
        raw = json.dumps(snapshot).encode("utf-8")
        sha = hashlib.sha256(raw).hexdigest()
        receipt = {
            "schema_version": 1, "status": "RAW_CAPTURE_ONLY",
            "request_url": url, "response_url": url,
            "http_status": 200, "body_file": "response.bin",
            "body_bytes": len(raw),
            "body_sha256": "a" * 64 if tamper else sha,
            "request_started_at_utc": "2026-10-25T11:59:59Z",
            "retrieved_at_utc": "2026-10-25T12:00:00Z",
        }
        (path / "response.bin").write_bytes(raw)
        (path / "receipt.json").write_text(json.dumps(receipt))
        return path, receipt
    return fn


def run_review(freeze_root, capture_root, *, capture_fn=None, at="2026-10-25T12:00:00Z"):
    with patch.object(archive, "now", return_value="2026-10-25T13:00:00Z"), (
            patch.object(extract_espn_outcome, "datetime", FutureClock)):
        return review(freeze_root, capture_root=capture_root, now_utc=at,
                      capture_fn=capture_fn or fake_capture())


class PostmatchTests(unittest.TestCase):
    def test_actual_fulltime_scores_frozen_prediction_with_original_espn_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            result = run_review(root, Path(d, "captured"))
            self.assertEqual(result["total_frozen"], 1)
            self.assertEqual(result["research_scored"], 1, result["fixtures"])
            self.assertEqual(result["unresolved_frozen"], 0)
            self.assertEqual(result["fixtures"][0]["score"]["actual_direction"], "H")
            self.assertEqual(result["fixtures"][0]["score"]["actual_goals"], {"home": 2, "away": 1})
            self.assertEqual(result["fixtures"][0]["source_adapter"], "espn-scoreboard-regulation-full-time-v1")
            self.assertRegex(result["fixtures"][0]["raw_espn_body_sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(result["all_frozen_matches_scored"])
            self.assertEqual(result["descriptive_metrics_only_if_complete"]["cases"], 1)
            self.assertFalse(result["fixtures"][0]["original_json_m100_release_gate_binding"])
            self.assertFalse(result["production_ready"])
            self.assertEqual(result["official_m100_scored"], 0)
            self.assertFalse(result["official_m100_release_gate_changed"])

    def test_pending_when_match_is_not_old_enough_and_never_capture(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            def never_capture(*args, **kwargs):
                raise AssertionError("should not fetch before likely full-time")
            result = run_review(root, Path(d, "captures"), capture_fn=never_capture,
                                at="2026-10-24T16:00:00Z")
            self.assertEqual(result["status_counts"]["AWAITING_POSSIBLE_FULL_TIME"], 1)
            self.assertEqual(result["research_scored"], 0)
            self.assertIsNone(result["descriptive_metrics_only_if_complete"])

    def test_in_progress_cannot_score_even_if_capture_exists(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            result = run_review(root, Path(d, "captures"), capture_fn=fake_capture(completed=False))
            self.assertEqual(result["research_scored"], 0)
            self.assertEqual(result["fixtures"][0]["status"], "POSTMATCH_EVIDENCE_PENDING")
            self.assertIsNone(result["descriptive_metrics_only_if_complete"])

    def test_original_espn_body_hash_tampering_refuses_result(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            result = run_review(root, Path(d, "captures"), capture_fn=fake_capture(tamper=True))
            self.assertEqual(result["research_scored"], 0)
            self.assertIsNone(result["descriptive_metrics_only_if_complete"])

    def test_mismatched_original_espn_team_id_never_scored(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            result = run_review(root, Path(d, "captures"),
                                capture_fn=fake_capture(score_team_id="999"))
            self.assertEqual(result["research_scored"], 0)
            self.assertIsNone(result["descriptive_metrics_only_if_complete"])

    def test_away_win_and_draw_use_actual_verified_final_scores(self):
        for fulltime, direction in (("0-2", "A"), ("1-1", "D")):
            with self.subTest(score=fulltime), tempfile.TemporaryDirectory() as d:
                root = prepare(d)
                report = run_review(root, Path(d, "captures"), capture_fn=fake_capture(score=fulltime))
                self.assertEqual(report["fixtures"][0]["score"]["actual_direction"], direction)

    def test_duplicate_index_frozen_id_blocks_all_scoring(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            path = root / "frozen_research_index.json"
            report = json.loads(path.read_text())
            report["fixtures"].append(copy.deepcopy(report["fixtures"][0]))
            report["frozen_research_forecasts"] = 2
            path.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "duplicate_frozen_match_id"):
                run_review(root, Path(d, "captures"))

    def test_manifest_hash_changed_rejected_never_scored(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            report = json.loads((root / "frozen_research_index.json").read_text())
            archive_path = root / "freezes" / report["fixtures"][0]["research_archive"]
            (archive_path / "manifest.json").write_bytes(b'{"tampered":true}')
            result = run_review(root, Path(d, "captures"))
            self.assertEqual(result["research_scored"], 0)
            self.assertEqual(result["fixtures"][0]["status"], "OUTCOME_OR_FROZEN_EVIDENCE_BLOCKED")

    def test_changed_archived_original_team_name_is_not_scored(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            report = json.loads((root / "frozen_research_index.json").read_text())
            archive_path = root / "freezes" / report["fixtures"][0]["research_archive"]
            content = json.loads((archive_path / "input.json").read_bytes())
            content["research_source_notes"]["espn_home_team_name"] = "Forged Name"
            (archive_path / "input.json").write_text(json.dumps(content))
            result = run_review(root, Path(d, "captures"))
            self.assertEqual(result["research_scored"], 0)

    def test_two_frozen_one_invalid_never_publishes_partial_accuracy(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            index_path = root / "frozen_research_index.json"
            data = json.loads(index_path.read_text())
            duplicate = copy.deepcopy(data["fixtures"][0])
            duplicate["match_id"] = "espn:eng.1:1000"
            data["fixtures"].append(duplicate)
            data["frozen_research_forecasts"] = 2
            index_path.write_text(json.dumps(data))
            result = run_review(root, Path(d, "captures"))
            self.assertEqual(result["total_frozen"], 2)
            self.assertEqual(result["research_scored"], 1)
            self.assertEqual(result["unresolved_frozen"], 1)
            self.assertIsNone(result["descriptive_metrics_only_if_complete"])

    def test_upstream_network_error_is_not_a_fake_score(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            def offline(*args, **kwargs):
                raise OSError("provider down")
            result = run_review(root, Path(d, "captures"), capture_fn=offline)
            self.assertEqual(result["research_scored"], 0)
            self.assertIn("capture_failed", str(result["fixtures"][0].get("reasons")))

    def test_unknown_frozen_league_cannot_be_scoreboard_relabelled(self):
        with tempfile.TemporaryDirectory() as d:
            root = prepare(d)
            path = root / "frozen_research_index.json"
            data = json.loads(path.read_text())
            data["fixtures"][0]["match_id"] = "espn:ned.1:999"
            path.write_text(json.dumps(data))
            result = run_review(root, Path(d, "captures"))
            self.assertEqual(result["research_scored"], 0)
            self.assertIsNone(result["descriptive_metrics_only_if_complete"])


if __name__ == "__main__":
    unittest.main()
