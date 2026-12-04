"""Validate standalone Windows source runner with NO ESPN network or paid CI."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.m100_windows_forward_runner import run_capture

NOW = datetime(2026, 11, 4, 7, 0, tzinfo=timezone.utc)
SHA = "1" * 40
MID = "espn:eng.1:12345"
KICKOFF = "2026-11-06T20:00:00Z"


def _write(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                 encoding="utf-8")


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class FakeStageRunner:
    def __init__(self, *, fail=None, corrupt=None, frozen_count=1):
        self.fail = fail
        self.corrupt = corrupt
        self.frozen_count = frozen_count
        self.calls = []
        self.index_path = None

    def __call__(self, command, *, cwd):
        script = Path(command[0]).name
        self.calls.append(script)
        if script == self.fail:
            return SimpleNamespace(returncode=2, stdout="",
                                   stderr="simulated missing real source")
        value = lambda token: command[command.index(token) + 1]
        if script == "m100_forward_fixture_capture.py":
            root = Path(value("--output-dir"))
            root.mkdir(parents=True)
            self.index_path = root / "forward_index.json"
            _write(self.index_path, {
                "status": "ALL_REQUESTED_SNAPSHOTS_CAPTURED_RESEARCH_ONLY",
                "production_ready": False,
                "collection_started_utc": NOW.isoformat(),
                "scheduled_fixtures_observed": 1,
                "fixtures": [{
                    "match_id": MID, "kickoff_utc": KICKOFF,
                    "home_team": {"id": "100", "name": "H"},
                    "away_team": {"id": "200", "name": "A"},
                    "production_ready": False,
                }]})
        elif script == "audit_forward_fixture_source_bytes.py":
            _write(value("--output"), {
                "status": "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED",
                "source_index_sha256": ("f" * 64 if self.corrupt == "raw"
                                        else _hash(self.index_path)),
                "fixture_count": 1, "byte_bound_fixtures": 1,
                "issues": [], "production_ready": False})
        elif script == "m100_forward_market_ledger.py":
            _write(value("--output"), {
                "status": "CAPTURED_MARKET_OBSERVATIONS_UNAUTHENTICATED",
                "current_forward_index_sha256": (
                    "f" * 64 if self.corrupt == "market"
                    else _hash(self.index_path)),
                "observations_total": 0, "observations": [],
                "true_opening_latest_quote_verified": False,
                "independent_bookmaker_consensus_verified": False,
                "production_ready": False})
        elif script == "m100_forward_market_movement_audit.py":
            _write(value("--output"), {
                "status": "LOCAL_CAPTURE_DELTAS_RESEARCH_UNAUTHENTICATED",
                "production_ready": False})
        elif script == "m100_forward_injury_capture.py":
            _write(value("--output"), {
                "status": "INJURY_SOURCE_RAW_CAPTURED_NOT_VALIDATED",
                "forward_fixture_index_sha256": _hash(self.index_path),
                "payload_state_counts": {}, "captured_raw_responses": 0,
                "verified_injury_records_for_model": 0,
                "lineups_requested_or_required": False,
                "roster_player_id_binding_verified": False,
                "production_ready": False})
        elif script == "m100_forward_research_freeze.py":
            _write(Path(value("--output-dir")) / "frozen_research_index.json", {
                "status": "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION",
                "production_ready": False,
                "fixture_index_sha256": _hash(self.index_path),
                "source_index_collection_started_utc": NOW.isoformat(),
                "planned_fixtures_observed": 1,
                "frozen_research_forecasts": self.frozen_count,
                "not_frozen_count": 1 - self.frozen_count,
                "reason_counts": ({
                    "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY": 1}
                    if self.frozen_count else {
                        "LEAGUE_NOT_COVERED_BY_XG_ARCHIVE": 1}),
                "fixtures": [{
                    "match_id": MID, "espn_kickoff_utc": KICKOFF,
                    "direction": "NO_CALL", "production_ready": False,
                    "status": ("FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"
                               if self.frozen_count else "NOT_FROZEN"),
                    "real_forecast_frozen": self.frozen_count > 0,
                    "reason": (None if self.frozen_count else
                               "LEAGUE_NOT_COVERED_BY_XG_ARCHIVE"),
                }]})
        elif script == "m100_source_coverage_audit.py":
            from scripts.m100_source_coverage_audit import audit
            root = Path(value("--data-root"))
            names = (
                "m100_forward_fixture_index.json",
                "m100_forward_frozen_research_index.json",
                "m100_forward_market_observation_ledger.json",
                "m100_forward_injury_capture_summary.json",
                "m100_forward_fixture_raw_audit.json",
            )
            blobs = [(root / p).read_bytes() for p in names]
            report = audit(*blobs, as_of_utc=value("--as-of"))
            _write(value("--output"), report)
            if report["blockers"]:
                return SimpleNamespace(returncode=1, stdout="",
                                       stderr="cross-file sources rejected")
        elif script == "m100_batch_schedule_capture.py":
            _write(value("--output"), {
                "status": "SOURCE_BOUND_BATCH_SCHEDULE_RESEARCH_ONLY",
                "production_ready": False})
        else:
            raise AssertionError(f"unexpected stage: {script}")
        return SimpleNamespace(returncode=0, stdout="offline mock",
                               stderr="")


def prepared(tmp):
    repository = Path(tmp) / "repo"
    repository.mkdir(exist_ok=True)
    manifest = repository / "manifest.json"
    history = repository / "history.jsonl"
    manifest.write_text('{"raw_response_bytes_archived":false}', encoding="utf-8")
    history.write_text('{"real_xg_source":"mock_for_contract_test_only"}\n',
                       encoding="utf-8")
    return repository, manifest, history


def invoke(tmp, fake, **extra):
    repo, manifest, history = prepared(tmp)
    return run_capture(Path(tmp) / "evidence", repository=repo,
                       manifest=manifest, history=history,
                       model_commit_sha=SHA, runner=fake,
                       now_fn=lambda: NOW, **extra)


class WindowsRunnerTests(unittest.TestCase):
    def test_same_batch_chain_is_checked_and_production_never_opens(self):
        with TemporaryDirectory() as tmp:
            mock = FakeStageRunner()
            result = invoke(tmp, mock)
            self.assertEqual(result["status"], "RESEARCH_FREEZE_ARCHIVED_NOT_PRODUCTION")
            self.assertEqual(result["blockers"], [])
            self.assertEqual(result["research_forecasts_frozen"], 1)
            self.assertEqual(result["stages"]["same_batch_source_coverage"]["returncode"], 0)
            self.assertFalse(result["production_ready"])
            self.assertFalse(result["starting_lineups_required"])
            self.assertIn("m100_forward_research_freeze.py", mock.calls)
            report = json.loads((Path(tmp) / "evidence/local_pipeline_result.json").read_text())
            self.assertEqual(report["stages"]["fixtures"]["output_sha256"],
                             _hash(Path(tmp) / "evidence/fixture_sources/forward_index.json"))
            self.assertEqual(report, result)

    def test_frozen_zero_is_not_one_successful_model_forecast(self):
        with TemporaryDirectory() as tmp:
            result = invoke(tmp, FakeStageRunner(frozen_count=0))
            self.assertEqual(result["status"],
                             "RESEARCH_ARCHIVE_WITH_ZERO_ELIGIBLE_FORECASTS")
            self.assertEqual(result["research_forecasts_frozen"], 0)
            self.assertFalse(result["prediction_accuracy_validated"])

    def test_full_network_failure_retains_blocked_receipt_not_fake_index(self):
        with TemporaryDirectory() as tmp:
            fake = FakeStageRunner(fail="m100_forward_fixture_capture.py")
            result = invoke(tmp, fake)
            self.assertEqual(result["status"], "RESEARCH_EVIDENCE_PIPELINE_BLOCKED")
            self.assertIn("future_fixture_acquisition_failed", result["blockers"])
            self.assertNotIn("m100_forward_research_freeze.py", fake.calls)
            self.assertTrue((Path(tmp) / "evidence/local_pipeline_result.json").exists())

    def test_local_raw_integrity_failure_stops_freezing(self):
        with TemporaryDirectory() as tmp:
            fake = FakeStageRunner(corrupt="raw")
            result = invoke(tmp, fake)
            self.assertIn("original_fixture_byte_audit_not_source_bound", result["blockers"])
            self.assertNotIn("m100_forward_research_freeze.py", fake.calls)

    def test_market_break_never_becomes_verified_bookmaker_data(self):
        with TemporaryDirectory() as tmp:
            fake = FakeStageRunner(corrupt="market")
            result = invoke(tmp, fake)
            self.assertIn("market_observation_missing_not_imputed", result["blockers"])
            self.assertEqual(result["status"], "RESEARCH_FREEZE_ARCHIVED_WITH_SOURCE_GAPS")
            self.assertNotIn("m100_forward_market_movement_audit.py", fake.calls)
            self.assertFalse(result["production_ready"])

    def test_optional_injury_outage_skips_injuries_not_entire_match(self):
        with TemporaryDirectory() as tmp:
            fake = FakeStageRunner(fail="m100_forward_injury_capture.py")
            result = invoke(tmp, fake)
            self.assertIn("injury_source_missing_skipped_no_lineups",
                          result["blockers"])
            self.assertEqual(result["research_forecasts_frozen"], 1)
            self.assertFalse(result["production_ready"])
            self.assertNotIn("m100_source_coverage_audit.py", fake.calls)

    def test_malformed_optional_market_does_not_abort_xg_research_freeze(self):
        with TemporaryDirectory() as tmp:
            class BrokenMarket(FakeStageRunner):
                def __call__(self, command, *, cwd):
                    reply = super().__call__(command, cwd=cwd)
                    if Path(command[0]).name == "m100_forward_market_ledger.py":
                        Path(command[command.index("--output") + 1]).write_text("{ invalid")
                    return reply
            fake = BrokenMarket()
            result = invoke(tmp, fake)
            self.assertEqual(result["status"], "RESEARCH_FREEZE_ARCHIVED_WITH_SOURCE_GAPS")
            self.assertEqual(result["research_forecasts_frozen"], 1)
            self.assertIn("market_observation_missing_not_imputed", result["blockers"])
            self.assertIn("m100_forward_research_freeze.py", fake.calls)
            self.assertFalse(result["production_ready"])

    def test_requested_schedule_failure_is_explicit_but_not_a_match_skip(self):
        with TemporaryDirectory() as tmp:
            fake = FakeStageRunner(fail="m100_batch_schedule_capture.py")
            result = invoke(tmp, fake, schedule_leagues=("eng.1",))
            self.assertEqual(result["status"], "RESEARCH_FREEZE_ARCHIVED_WITH_SOURCE_GAPS")
            self.assertEqual(result["research_forecasts_frozen"], 1)
            self.assertIn("requested_schedule_capture_unavailable_not_imputed",
                          result["blockers"])
            self.assertFalse(result["starting_lineups_required"])

    def test_invalid_configuration_writes_no_evidence_dir(self):
        with TemporaryDirectory() as tmp:
            repo, manifest, history = prepared(tmp)
            out = Path(tmp) / "invalid-evidence"
            with self.assertRaisesRegex(ValueError, "invalid capture_leagues"):
                run_capture(out, repository=repo, manifest=manifest,
                            history=history, model_commit_sha=SHA,
                            capture_leagues=("eng.1", "eng.1"),
                            runner=FakeStageRunner(), now_fn=lambda: NOW)
            self.assertFalse(out.exists())

    def test_missing_git_commit_blocks_freeze_but_not_real_raw_capture(self):
        with TemporaryDirectory() as tmp:
            fake = FakeStageRunner()
            repo, manifest, history = prepared(tmp)
            result = run_capture(
                Path(tmp) / "evidence", repository=repo,
                manifest=manifest, history=history,
                model_commit_sha=None, git_head_fn=lambda repo: None,
                runner=fake, now_fn=lambda: NOW)
            self.assertIn("no_real_repository_commit_sha_for_research_freeze",
                          result["blockers"])
            self.assertNotIn("m100_forward_research_freeze.py", fake.calls)
            self.assertTrue((Path(tmp) / "evidence/fixture_sources/forward_index.json").exists())

    def test_immutable_output_root_and_optional_cup_schedule(self):
        with TemporaryDirectory() as tmp:
            result = invoke(tmp, FakeStageRunner(),
                            schedule_leagues=("eng.1", "uefa.europa"))
            self.assertIn("schedule_optional", result["stages"])
            with self.assertRaisesRegex(ValueError, "unique output root"):
                invoke(tmp, FakeStageRunner())


if __name__ == "__main__":
    unittest.main()
