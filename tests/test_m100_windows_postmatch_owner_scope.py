"""P1.9 Windows owner-registry source recovery: no real network or model calls."""
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.m100_windows_postmatch_runner import collect_reviews
from test_m100_windows_postmatch_runner import prior_run, MockPostmatch


def registry(*runs):
    records = []
    for id_, sha, match, when in runs:
        records.append({
            "run_id": str(id_), "index_sha256": sha,
            "analysis_run_started_at_utc": when,
            "frozen_match_count": 1, "frozen_match_ids": [match],
            "source_history_verified": False, "production_ready": False,
        })
    return {"status": "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY",
            "production_ready": False, "runs": records}


def retag_frozen_run(batch, run_id):
    """Make a second same-fixture archive index genuinely byte-distinct."""
    index = Path(batch)/"research_freezes"/"frozen_research_index.json"
    obj = json.loads(index.read_bytes())
    obj["github_run_id"] = str(run_id)
    index.write_text(json.dumps(obj, indent=2)+"\n", encoding="utf-8")
    sha = hashlib.sha256(index.read_bytes()).hexdigest()
    meta = Path(batch)/"local_pipeline_result.json"
    pipeline = json.loads(meta.read_bytes())
    pipeline["stages"]["research_freeze"]["output_sha256"] = sha
    meta.write_text(json.dumps(pipeline, indent=2)+"\n", encoding="utf-8")
    return sha


FIRST = ("11", "2026-10-23T15:00:00Z")
LATER = ("12", "2026-10-25T15:00:00Z")


def invoke(evidence, output, frozen_registry, fake, *, max_batches=40):
    return collect_reviews(evidence, output, owner_registry=frozen_registry,
                           runner=fake, max_batches=max_batches)


class WindowsOriginalOwnerRecoveryTests(unittest.TestCase):
    def test_replayed_original_owner_only_and_not_duplicate_newer(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp); evidence = root/"evidence"; evidence.mkdir()
            _, first = prior_run(evidence, "m100-old-owner", match="espn:eng.1:1")
            later_path, _ = prior_run(evidence, "m100-late-duplicate", match="espn:eng.1:1",
                                      frozen_probabilities={"H": 0.5, "D": 0.3, "A": 0.2})
            later = retag_frozen_run(later_path, LATER[0])
            doc = registry((FIRST[0], first, "espn:eng.1:1", FIRST[1]),
                           (LATER[0], later, "espn:eng.1:1", LATER[1]))
            fake = MockPostmatch()
            result = invoke(evidence, root/"review", doc, fake)
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(result["required_original_owner_run_indices"], 1)
            self.assertEqual(result["registered_earliest_owner_unique_fixtures"], 1)
            self.assertEqual(result["original_owner_source_bytes_and_frozen_predictions_rechecked_fixtures"], 1)
            self.assertTrue(result["all_registered_earliest_owner_source_evidence_locally_rechecked"])
            self.assertTrue(result["source_owner_selection_from_full_registry_applied"])
            self.assertFalse(result["aggregate_predictive_accuracy_calculated"])
            self.assertIn("non_original_owner_index_omitted",
                          result["rejected_or_duplicate_run_indices"][0]["reason"])

    def test_missing_earliest_run_is_visible_and_not_replaced(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            _, first = prior_run(evidence, "m100-owner", match="espn:eng.1:1")
            _, new = prior_run(evidence, "m100-other", match="espn:eng.1:2")
            (evidence/"m100-other"/"local_pipeline_result.json").unlink()
            doc=registry((FIRST[0],first,"espn:eng.1:1",FIRST[1]),
                         (LATER[0],new,"espn:eng.1:2",LATER[1]))
            fake=MockPostmatch()
            result=invoke(evidence,root/"review",doc,fake)
            self.assertEqual(result["registered_earliest_owner_unique_fixtures"],2)
            self.assertEqual(result["original_owner_source_bytes_and_frozen_predictions_rechecked_fixtures"],1)
            self.assertEqual(len(result["missing_original_owner_run_indices"]),1)
            self.assertEqual(result["missing_original_owner_run_indices"][0]["run_id"],"12")
            self.assertIn("espn:eng.1:2",
                          result["original_owner_fixtures_without_rechecked_source_evidence"])
            self.assertFalse(result["all_registered_earliest_owner_source_evidence_locally_rechecked"])

    def test_only_later_duplicate_never_substitutes_first_owner(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            _, first = prior_run(evidence, "m100-original", match="espn:eng.1:1")
            later_path, _ = prior_run(evidence, "m100-later", match="espn:eng.1:1",
                                      frozen_probabilities={"H": 0.5,"D": 0.3,"A": 0.2})
            later = retag_frozen_run(later_path, LATER[0])
            (evidence/"m100-original"/"research_freezes/frozen_research_index.json").unlink()
            doc=registry((FIRST[0],first,"espn:eng.1:1",FIRST[1]),
                         (LATER[0],later,"espn:eng.1:1",LATER[1]))
            fake=MockPostmatch()
            result=invoke(evidence,root/"review",doc,fake)
            self.assertEqual(fake.calls,[])
            self.assertEqual(result["original_owner_source_bytes_and_frozen_predictions_rechecked_fixtures"],0)
            self.assertEqual(len(result["missing_original_owner_run_indices"]),1)
            self.assertFalse(result["all_eligible_distinct_runs_fully_reviewed"])

    def test_frozen_source_and_registry_identity_must_match(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            _, first=prior_run(evidence,"m100-wrong",match="espn:eng.1:1")
            doc=registry((FIRST[0],first,"espn:eng.1:999",FIRST[1]))
            fake=MockPostmatch()
            result=invoke(evidence,root/"review",doc,fake)
            self.assertFalse(fake.calls)
            self.assertIn("original_owner_fixture_ids_or_run_id",
                          result["rejected_or_duplicate_run_indices"][0]["reason"])
            self.assertFalse(result["all_registered_earliest_owner_source_evidence_locally_rechecked"])

    def test_budget_processes_oldest_owner_instead_of_dir_alphabetical(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            _, older=prior_run(evidence,"m100-z-older",match="espn:eng.1:1")
            _, newer=prior_run(evidence,"m100-a-newer",match="espn:eng.1:2")
            doc=registry((FIRST[0],older,"espn:eng.1:1",FIRST[1]),
                         (LATER[0],newer,"espn:eng.1:2",LATER[1]))
            fake=MockPostmatch()
            result=invoke(evidence,root/"review",doc,fake,max_batches=1)
            self.assertEqual(len(fake.calls),1)
            self.assertEqual(result["per_batch_reviews"][0]["frozen_index_sha256"],older)
            self.assertEqual(result["unprocessed_due_to_batch_limit"],1)
            self.assertEqual(result["original_owner_source_bytes_and_frozen_predictions_rechecked_fixtures"],1)
            self.assertFalse(result["all_registered_earliest_owner_source_evidence_locally_rechecked"])

    def test_invalid_original_body_never_counts_as_verified_owner(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            _, first=prior_run(evidence,"m100-owner",match="espn:eng.1:1")
            doc=registry((FIRST[0],first,"espn:eng.1:1",FIRST[1]))
            result=invoke(evidence,root/"review",doc,MockPostmatch(bad_source=True))
            self.assertEqual(result["original_owner_source_bytes_and_frozen_predictions_rechecked_fixtures"],0)
            self.assertEqual(result["original_owner_fixtures_without_rechecked_source_evidence"],
                             ["espn:eng.1:1"])
            self.assertFalse(result["all_registered_earliest_owner_source_evidence_locally_rechecked"])

    def test_two_distinct_owner_runs_cannot_share_same_index_digest(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            _, first=prior_run(evidence,"m100-first",match="espn:eng.1:1")
            doc=registry((FIRST[0],first,"espn:eng.1:1",FIRST[1]),
                         (LATER[0],first,"espn:eng.1:2",LATER[1]))
            with self.assertRaisesRegex(ValueError,"share_frozen_index_sha256"):
                invoke(evidence,root/"review",doc,MockPostmatch())
            self.assertFalse((root/"review").exists())

    def test_durably_restored_registered_index_without_pipeline_manifest(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            source, _=prior_run(evidence,"m100-intermediate",match="espn:eng.1:1")
            original_sha=retag_frozen_run(source,"11")
            restored=evidence/"11"
            restored.mkdir()
            original=source/"research_freezes"
            shutil.move(str(original/"frozen_research_index.json"),
                        str(restored/"frozen_research_index.json"))
            shutil.move(str(original/"freezes"),str(restored/"freezes"))
            shutil.rmtree(source)
            self.assertFalse((restored/"local_pipeline_result.json").exists())
            fake=MockPostmatch()
            doc=registry(("11",original_sha,"espn:eng.1:1",FIRST[1]))
            actual=invoke(evidence,root/"reviews",doc,fake)
            self.assertEqual(len(fake.calls),1)
            self.assertEqual(actual["original_owner_source_bytes_and_frozen_predictions_rechecked_fixtures"],1)
            self.assertTrue(actual["all_registered_earliest_owner_source_evidence_locally_rechecked"])

    def test_restored_archive_owner_directory_must_match_registered_run(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            source,_=prior_run(evidence,"m100-intermediate",match="espn:eng.1:1")
            original_sha=retag_frozen_run(source,"11")
            restored=evidence/"12"
            restored.mkdir()
            original=source/"research_freezes"
            shutil.move(str(original/"frozen_research_index.json"),
                        str(restored/"frozen_research_index.json"))
            shutil.move(str(original/"freezes"),str(restored/"freezes"))
            shutil.rmtree(source)
            fake=MockPostmatch()
            doc=registry(("11",original_sha,"espn:eng.1:1",FIRST[1]))
            actual=invoke(evidence,root/"reviews",doc,fake)
            self.assertFalse(fake.calls)
            self.assertEqual(len(actual["missing_original_owner_run_indices"]),1)
            self.assertFalse(actual["all_registered_earliest_owner_source_evidence_locally_rechecked"])

    def test_default_unscoped_mode_backward_compatible(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); evidence=root/"evidence"; evidence.mkdir()
            prior_run(evidence,"m100-original",match="espn:eng.1:1")
            actual=collect_reviews(evidence,root/"review",runner=MockPostmatch())
            self.assertIsNone(actual["registered_earliest_owner_unique_fixtures"])
            self.assertFalse(actual["source_owner_selection_from_full_registry_applied"])
            self.assertFalse(actual["aggregate_predictive_accuracy_calculated"])


if __name__=="__main__":
    unittest.main()
