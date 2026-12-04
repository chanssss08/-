"""Tests for byte-exact persistence of earliest-frozen forecast inputs and source bundles."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.m100_durable_frozen_forecast_archive import (
    check, empty_index, ingest, path_for, sha_obj,
)
from test_m100_durable_espn_postmatch_bytes import observed_context, ROOT


class DurableFrozenForecastArchiveTests(unittest.TestCase):
    def test_archives_original_run_index_and_all_four_bundle_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, match_id, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp) / "archive"
            saved, report = ingest(registry, empty_index(), frozen_root=frozen, archive_root=archive)
            self.assertEqual(len(saved["cases"]), 1)
            self.assertEqual(len(saved["runs"]), 1)
            self.assertEqual(saved["cases"][0]["match_id"], match_id)
            self.assertTrue(report["complete_for_all_first_frozen_forecasts"])
            self.assertEqual(report["durably_archived_earliest_frozen_forecasts"], 1)
            self.assertEqual(report["unique_content_addressed_file_counts"]["input"], 1)
            self.assertEqual(report["unique_content_addressed_file_counts"]["source_code"], 1)
            verified = check(registry, saved, archive)
            self.assertTrue(verified["complete_for_all_first_frozen_forecasts"])
            self.assertFalse(verified["production_ready"])

    def test_missing_original_freeze_bundle_is_not_reconstructed(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, _, frozen, _, _ = observed_context(tmp)
            with self.assertRaisesRegex(ValueError, "missing_original_frozen_run_index"):
                ingest(registry, empty_index(), frozen_root=Path(tmp)/"missing", archive_root=Path(tmp)/"archive")

    def test_registered_index_sha_mismatch_blocks_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, _, frozen, _, _ = observed_context(tmp)
            idx = frozen / "39982369730" / "frozen_research_index.json"
            if not idx.exists():
                run_id = registry["runs"][0]["run_id"]
                idx = frozen / run_id / "frozen_research_index.json"
            idx.write_bytes(idx.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "original_frozen_index_sha_mismatch"):
                ingest(registry, empty_index(), frozen_root=frozen, archive_root=Path(tmp)/"archive")

    def test_modified_archived_input_bytes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, _, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp)/"archive"
            saved, _ = ingest(registry, empty_index(), frozen_root=frozen, archive_root=archive)
            row = saved["cases"][0]
            p = path_for(archive, "input", row["original_frozen_input_sha256"])
            p.write_text("tampered\n", encoding="ascii")
            with self.assertRaises(ValueError):
                check(registry, saved, archive)

    def test_changed_case_metadata_cannot_pass_record_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, _, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp)/"archive"
            saved, _ = ingest(registry, empty_index(), frozen_root=frozen, archive_root=archive)
            saved["cases"][0]["model_version"] = "M100-FAKE"
            with self.assertRaisesRegex(ValueError, "archived_freeze_case_binding_invalid"):
                check(registry, saved, archive)

    def test_original_source_zip_member_hashes_are_revalidated(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, _, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp)/"archive"
            saved, _ = ingest(registry, empty_index(), frozen_root=frozen, archive_root=archive)
            row = saved["cases"][0]
            p = path_for(archive, "source_code", row["original_frozen_source_code_zip_sha256"])
            p.write_bytes(p.read_bytes()[:-4] + b"AAAA")
            with self.assertRaises(ValueError):
                check(registry, saved, archive)

    def test_duplicate_frozen_match_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, _, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp)/"archive"
            saved, _ = ingest(registry, empty_index(), frozen_root=frozen, archive_root=archive)
            saved["cases"].append(copy.deepcopy(saved["cases"][0]))
            with self.assertRaisesRegex(ValueError, "unknown_or_duplicate_archived_freeze_case"):
                check(registry, saved, archive)

    def test_archive_cannot_claim_publisher_authentication_or_production(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, _, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp)/"archive"
            saved, _ = ingest(registry, empty_index(), frozen_root=frozen, archive_root=archive)
            for key in ("production_ready", "model_commit_identity_authenticated",
                        "external_timestamp_verified", "publisher_identity_authenticated",
                        "official_m100_accuracy_authorized"):
                bad = copy.deepcopy(saved)
                bad[key] = True
                with self.subTest(key=key), self.assertRaises(ValueError):
                    check(registry, bad, archive)

    def test_live_archive_inventory_is_34_of_expanded_50_not_production(self):
        registry = json.loads((ROOT/"data/matches/m100_forward_freeze_registry.json").read_bytes())
        saved = json.loads((ROOT/"data/matches/m100_durable_frozen_forecasts_index.json").read_bytes())
        archive = ROOT/"data/matches/m100_durable_frozen_forecasts"
        report = check(registry, saved, archive)
        # The registry grew from 34 to 50 after this original archive was
        # committed. Historical original bytes remain valid, but cannot
        # falsely certify the 16 subsequently registered matches.
        self.assertEqual(report["registered_distinct_fixtures"], 50)
        self.assertEqual(report["durably_archived_earliest_frozen_forecasts"], 34)
        self.assertEqual(report["original_registered_run_indexes"], 3)
        self.assertFalse(report["complete_for_all_first_frozen_forecasts"])
        self.assertTrue(report["archived_original_owner_run_sets_complete"])
        self.assertEqual(report["missing_earliest_frozen_forecasts"], 16)
        self.assertEqual(report["missing_earliest_owner_run_ids"], ["41260381993"])
        self.assertTrue(saved["original_model_inputs_persisted"])
        counts = report["unique_content_addressed_file_counts"]
        self.assertEqual(counts, {"index": 3, "manifest": 34, "input": 34,
                                  "prediction": 34, "source_code": 3})
        for folder, expected in (("index", 3), ("manifest", 34), ("input", 34),
                                 ("prediction", 34), ("source_code", 3)):
            self.assertEqual(len(list((archive/folder).glob("*.gz.b64"))), expected)
        self.assertFalse(report["production_ready"])
        self.assertFalse(report["publisher_identity_authenticated"])
        self.assertFalse(report["external_freeze_clock_verified"])

    def test_new_registry_owner_keeps_old_original_bytes_verifiable(self):
        # A small synthetic old archive can be a complete subset of a
        # newly expanded registry, without promoting completeness.
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, mid, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp) / "archive"
            saved, _ = ingest(registry, empty_index(),
                              frozen_root=frozen, archive_root=archive)
            new = copy.deepcopy(registry)
            new["runs"].append({
                "run_id": "99999123456",
                "index_sha256": "f"*64,
                "analysis_run_started_at_utc": "2026-12-01T01:00:00Z",
                "frozen_match_ids": ["espn:eng.1:99999"],
                "frozen_match_count": 1,
                "source_history_verified": False,
                "production_ready": False,
            })
            report = check(new, saved, archive)
            self.assertFalse(report["complete_for_all_first_frozen_forecasts"])
            self.assertEqual(report["durably_archived_earliest_frozen_forecasts"], 1)
            self.assertEqual(report["registered_distinct_fixtures"], 2)
            self.assertEqual(report["missing_earliest_owner_run_ids"], ["99999123456"])
            self.assertEqual(report["missing_earliest_frozen_forecasts"], 1)

    def test_partial_saved_original_owner_run_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, mid, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp) / "archive"
            saved, _ = ingest(registry, empty_index(),
                              frozen_root=frozen, archive_root=archive)
            bad = copy.deepcopy(saved)
            bad["cases"] = []
            with self.assertRaisesRegex(ValueError,
                                        "archived_owner_run_and_case_set_mismatch"):
                check(registry, bad, archive)

    def test_workflow_archives_forecasts_before_publishing_and_release_gate_verifies(self):
        workflow = (ROOT/".github/workflows/m100-forward-postmatch.yml").read_text()
        release = (ROOT/".github/workflows/m99_release_gate.yml").read_text()
        self.assertIn("scripts/m100_durable_frozen_forecast_archive.py", workflow)
        self.assertIn("steps.durable_forecasts.outcome == 'success'", workflow)
        self.assertIn("durable_frozen_forecasts_index.json", workflow)
        self.assertIn("scripts/m100_durable_frozen_forecast_archive.py", release)
        self.assertIn("--verify-only", release)


if __name__ == "__main__":
    unittest.main()
