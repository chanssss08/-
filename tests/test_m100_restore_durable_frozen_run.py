"""Restore original earliest frozen forecasts if GitHub artifacts have expired."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.m100_restore_durable_frozen_run import restore, main
from scripts.m100_durable_frozen_forecast_archive import (
    empty_index, ingest, decode_frozen_blob,
)
from scripts.m100_forward_postmatch_review import review
from scripts import extract_espn_outcome
from test_m100_durable_espn_postmatch_bytes import observed_context
from test_m100_forward_postmatch_review import fake_capture, FutureClock, run_review

ROOT = Path(__file__).resolve().parents[1]


class RestoreEarliestOriginalRunTests(unittest.TestCase):
    def test_restore_single_original_run_exactly_without_artifact_download(self):
        with tempfile.TemporaryDirectory() as td:
            registry, _, mid, original_root, _, _ = observed_context(td)
            archive_root = Path(td) / "archived"
            index, _ = ingest(registry, empty_index(), frozen_root=original_root,
                              archive_root=archive_root)
            rid = registry["runs"][0]["run_id"]
            dest = Path(td) / "restored"
            result = restore(registry, index, archive_root, run_id=rid,
                             output_root=dest)
            self.assertEqual(result["original_frozen_forecasts_restored"], 1)
            self.assertFalse(result["production_ready"])
            self.assertFalse(result["freeze_time_independently_verified"])
            root = dest / rid
            self.assertEqual(
                (root / "frozen_research_index.json").read_bytes(),
                (original_root / rid / "frozen_research_index.json").read_bytes())
            original = index["cases"][0]
            for kind, name, field in (
                ("manifest", "manifest.json", "original_frozen_manifest_sha256"),
                ("input", "input.json", "original_frozen_input_sha256"),
                ("prediction", "prediction.json", "original_frozen_prediction_sha256"),
                ("source_code", "source_code.zip", "original_frozen_source_code_zip_sha256")):
                expected = decode_frozen_blob(archive_root, kind, original[field])
                self.assertEqual(
                    (root / "freezes" / original["original_frozen_archive_id"] /
                     name).read_bytes(), expected)

    def test_restored_original_bundle_is_usable_by_postmatch_scorer(self):
        with tempfile.TemporaryDirectory() as td:
            registry, _, mid, original_root, _, _ = observed_context(td)
            archive_root = Path(td) / "archived"
            index, _ = ingest(registry, empty_index(), frozen_root=original_root,
                              archive_root=archive_root)
            rid = registry["runs"][0]["run_id"]
            dest = Path(td) / "restored"
            restore(registry, index, archive_root, run_id=rid, output_root=dest)
            # The synthetic scoreboard receipt claims 12:00 UTC on Oct 25,
            # so its original scoring helper fixes a 13:00 observation clock.
            result = run_review(
                dest/rid, Path(td)/"current_captures",
                capture_fn=fake_capture())
            self.assertEqual(result["frozen_index_sha256"], registry["runs"][0]["index_sha256"])
            self.assertEqual(result["total_frozen"], 1)
            self.assertEqual(result["research_scored"], 1)
            self.assertFalse(result["production_ready"])

    def test_restore_never_overwrites_an_existing_gh_download(self):
        with tempfile.TemporaryDirectory() as td:
            registry, _, mid, original_root, _, _ = observed_context(td)
            archive_root = Path(td)/"archive"
            index, _ = ingest(registry, empty_index(), frozen_root=original_root,
                              archive_root=archive_root)
            rid = registry["runs"][0]["run_id"]
            dest = Path(td)/"restored"
            (dest/rid).mkdir(parents=True)
            keeper = dest/rid/"original.txt"
            keeper.write_text("unchanged")
            with self.assertRaisesRegex(ValueError, "refusing_to_overwrite"):
                restore(registry, index, archive_root, run_id=rid, output_root=dest)
            self.assertEqual(keeper.read_text(), "unchanged")

    def test_tampered_archive_is_rejected_before_any_restored_run_created(self):
        with tempfile.TemporaryDirectory() as td:
            registry, _, mid, original_root, _, _ = observed_context(td)
            archive_root = Path(td)/"archive"
            index, _ = ingest(registry, empty_index(), frozen_root=original_root,
                              archive_root=archive_root)
            bad = copy.deepcopy(index)
            bad["cases"][0]["original_frozen_manifest_sha256"] = "a"*64
            dest = Path(td)/"restored"
            with self.assertRaises(ValueError):
                restore(registry, bad, archive_root,
                        run_id=registry["runs"][0]["run_id"], output_root=dest)
            self.assertFalse((dest / registry["runs"][0]["run_id"]).exists())

    def test_real_34_match_source_archive_restores_all_three_owner_runs(self):
        registry = json.loads((ROOT/"data/matches/m100_forward_freeze_registry.json").read_bytes())
        index = json.loads((ROOT/"data/matches/m100_durable_frozen_forecasts_index.json").read_bytes())
        origin = ROOT/"data/matches/m100_durable_frozen_forecasts"
        with tempfile.TemporaryDirectory() as td:
            total = 0
            for run in index["runs"]:
                rid = run["run_id"]
                result = restore(registry, index, origin, run_id=rid,
                                 output_root=td)
                total += result["original_frozen_forecasts_restored"]
                self.assertEqual(
                    hashlib.sha256((Path(td)/rid/"frozen_research_index.json").read_bytes()).hexdigest(),
                    run["registered_index_sha256"])
                self.assertFalse(result["used_original_workflow_artifact"])
            self.assertEqual(total, 34)
            # The current full registry has expanded to 50. The 34 exact
            # old original bytes must still restore, but cannot certify the
            # missing 16 newest original forecasts.
            self.assertEqual(
                len(json.loads((ROOT/"data/matches/m100_forward_freeze_registry.json").read_bytes())["runs"]),
                15)
            for rid in (r["run_id"] for r in index["runs"]):
                self.assertTrue((Path(td)/rid/"frozen_research_index.json").is_file())

    def test_new_registry_run_does_not_prevent_restoring_verified_old_owner(self):
        with tempfile.TemporaryDirectory() as td:
            original, _, _, old_root, _, _ = observed_context(td)
            archive_root=Path(td)/"archive"
            saved,_=ingest(original,empty_index(),frozen_root=old_root,
                           archive_root=archive_root)
            now=copy.deepcopy(original)
            now["runs"].append({
                "run_id":"99999123456","index_sha256":"f"*64,
                "analysis_run_started_at_utc":"2026-12-01T01:00:00Z",
                "frozen_match_ids":["espn:eng.1:99999"],
                "frozen_match_count":1,
                "source_history_verified":False,"production_ready":False,
            })
            old_id=original["runs"][0]["run_id"]
            out=restore(now,saved,archive_root,run_id=old_id,
                        output_root=Path(td)/"restored")
            self.assertFalse(out["current_full_registry_original_archive_complete"])
            self.assertEqual(out["current_registry_missing_original_forecast_count"],1)
            self.assertEqual(out["current_registry_missing_original_owner_runs"],
                             ["99999123456"])
            self.assertEqual(out["original_frozen_forecasts_restored"],1)
            self.assertTrue((Path(td)/"restored"/old_id/"frozen_research_index.json").is_file())

    def test_non_owner_duplicate_run_not_restored_as_first_prediction(self):
        registry = json.loads((ROOT/"data/matches/m100_forward_freeze_registry.json").read_bytes())
        index = json.loads((ROOT/"data/matches/m100_durable_frozen_forecasts_index.json").read_bytes())
        original_owner_ids = {r["run_id"] for r in index["runs"]}
        later = next(r["run_id"] for r in registry["runs"] if r["run_id"] not in original_owner_ids)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError, "not_durably_saved"):
                restore(registry, index, ROOT/"data/matches/m100_durable_frozen_forecasts",
                        run_id=later, output_root=td)

    def test_cli_audit_report_once_without_ever_overwriting(self):
        with tempfile.TemporaryDirectory() as td:
            registry, _, mid, original_root, _, _ = observed_context(td)
            archive_root = Path(td)/"archive"
            index, _ = ingest(registry, empty_index(), frozen_root=original_root,
                              archive_root=archive_root)
            root = Path(td)
            (root/"registry.json").write_text(json.dumps(registry))
            (root/"index.json").write_text(json.dumps(index))
            rid = registry["runs"][0]["run_id"]
            argv = [
                "--registry", str(root/"registry.json"),
                "--archive-index", str(root/"index.json"),
                "--archive-root", str(archive_root),
                "--run-id", rid,
                "--output-root", str(root/"restored"),
                "--audit-output", str(root/"status.json"),
            ]
            self.assertEqual(main(argv), 0)
            first = (root/"status.json").read_bytes()
            self.assertEqual(main(argv), 2)
            self.assertEqual((root/"status.json").read_bytes(), first)

    def test_workflow_expired_artifact_fallback_is_only_earliest_archive(self):
        flow = (ROOT/".github/workflows/m100-forward-postmatch.yml").read_text()
        self.assertIn("scripts/m100_restore_durable_frozen_run.py", flow)
        self.assertIn("m100_durable_frozen_forecasts_index.json", flow)
        self.assertIn("restored original archived earliest freeze", flow)
        self.assertIn("test_m100_restore_durable_frozen_run.py", flow)


if __name__ == "__main__":
    unittest.main()
