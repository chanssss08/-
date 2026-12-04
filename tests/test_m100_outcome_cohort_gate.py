"""M100 outcome source integrity and fail-closed full-cohort scoring."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import m100_prediction_archive as archive
from scripts import m100_release_gate as gate
from scripts.m100_outcome_bytes import audit_outcome_bytes
from test_m100_engine import envelope


def case_data(root):
    data = envelope()
    del data["analysis_at_utc"]
    with patch.object(archive, "now", return_value="2026-10-21T10:00:00Z"):
        folder = archive.freeze(data, root, model_commit_sha="a" * 40)
    target = data["target"]
    source_object = {**target, "completed": True, "home_goals": 1, "away_goals": 0}
    raw = archive.encoded(source_object)
    outcome = {**source_object, "retrieved_at_utc": "2026-10-25T00:00:00Z",
               "source_url": "https://example.org/fixture/target",
               "source_body_sha256": archive.digest(raw)}
    (root / "outcome.json").write_bytes(archive.encoded(outcome))
    (root / "source.json").write_bytes(raw)
    index = {
        "schema_version": 1, "model_scope": archive.SCOPE,
        "planned_match_ids": ["target"],
        "entries": [{"archive": folder.name, "match_id": "target",
                     "outcome": "outcome.json", "outcome_raw": "source.json"}]
    }
    (root / "m100_evidence_index.json").write_bytes(archive.encoded(index))
    return folder, outcome, raw, index


def calculate(root, index=None):
    if index is not None:
        (root / "m100_evidence_index.json").write_bytes(archive.encoded(index))
    with patch.object(archive, "now", return_value="2026-10-25T01:00:00Z"):
        return gate.build(root)


class OutcomeEvidenceTests(unittest.TestCase):
    def test_valid_byte_bound_complete_cohort_is_research_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, outcome, raw, _ = case_data(root)
            audit = audit_outcome_bytes(outcome, raw, target=envelope()["target"])
            self.assertFalse(audit["source_identity_authenticated"])
            self.assertFalse(audit["production_ready"])
            result = calculate(root)
            self.assertEqual(result["research_cohort_admission"],
                             "COMPLETE_BYTE_BOUND_UNAUTHENTICATED_RESEARCH")
            self.assertEqual(result["scored_matches"], 1)
            self.assertEqual(result["metrics"]["matches"], 1)
            self.assertTrue(result["outcome_raw_bytes_bound"])
            self.assertFalse(result["production_gate_open"])

    def test_result_hash_without_retained_bytes_cannot_be_scored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, _, index = case_data(root)
            del index["entries"][0]["outcome_raw"]
            report = calculate(root, index)
            self.assertEqual(report["scored_matches"], 0)
            self.assertIsNone(report["metrics"])
            self.assertFalse(report["outcome_raw_bytes_bound"])

    def test_one_missing_planned_fixture_blocks_all_aggregate_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, _, index = case_data(root)
            index["planned_match_ids"].append("fixture-2")
            report = calculate(root, index)
            self.assertEqual(report["missing_match_ids"], ["fixture-2"])
            self.assertEqual(report["candidate_scored_matches_suppressed_if_incomplete"], 1)
            self.assertEqual(report["scored_matches"], 0)
            self.assertIsNone(report["metrics"])
            self.assertEqual(report["scored_manifest_hashes"], {})

    def test_one_pending_result_blocks_all_aggregate_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, _, index = case_data(root)
            index["entries"][0].pop("outcome")
            index["entries"][0].pop("outcome_raw")
            report = calculate(root, index)
            self.assertEqual(report["pending_match_ids"], ["target"])
            self.assertEqual(report["scored_matches"], 0)
            self.assertIsNone(report["metrics"])

    def test_raw_source_tampering_blocks_entire_cohort(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_data(root)
            (root / "source.json").write_text('{"home_goals":9}', encoding="utf-8")
            report = calculate(root)
            self.assertEqual(report["scored_matches"], 0)
            self.assertIsNone(report["metrics"])
            self.assertTrue(any("mismatch" in reason for reason in report["blockers"]))

    def test_rehashing_a_different_score_still_fails_source_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, outcome, raw, _ = case_data(root)
            source = json.loads(raw)
            source["away_goals"] = 5
            tampered = archive.encoded(source)
            outcome["source_body_sha256"] = archive.digest(tampered)
            with self.assertRaisesRegex(ValueError, "raw_result_value_mismatch"):
                audit_outcome_bytes(outcome, tampered, target=envelope()["target"])

    def test_source_fixture_substitution_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, outcome, raw, _ = case_data(root)
            source = json.loads(raw)
            source["match_id"] = "opponent-other-fixture"
            replaced = archive.encoded(source)
            outcome["source_body_sha256"] = archive.digest(replaced)
            with self.assertRaisesRegex(ValueError, "raw_result_fixture_identity_mismatch"):
                audit_outcome_bytes(outcome, replaced, target=envelope()["target"])

    def test_duplicate_source_json_keys_rejected_even_with_valid_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, outcome, _, _ = case_data(root)
            forged = b'{"match_id":"target","match_id":"target"}'
            outcome["source_body_sha256"] = archive.digest(forged)
            with self.assertRaisesRegex(ValueError, "invalid_raw_result_json"):
                audit_outcome_bytes(outcome, forged, target=envelope()["target"])

    def test_false_completed_status_or_boolean_goals_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, outcome, raw, _ = case_data(root)
            for key, value in (("completed", False), ("home_goals", True)):
                source = json.loads(raw)
                source[key] = value
                replaced = archive.encoded(source)
                bad = {**outcome, key: value,
                       "source_body_sha256": archive.digest(replaced)}
                with self.subTest(key=key), self.assertRaises(ValueError):
                    audit_outcome_bytes(bad, replaced, target=envelope()["target"])

    def test_duplicate_index_entry_disallows_selected_winner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, _, index = case_data(root)
            index["entries"].append(dict(index["entries"][0]))
            report = calculate(root, index)
            self.assertEqual(report["scored_matches"], 0)
            self.assertIsNone(report["metrics"])
            self.assertTrue(any("duplicate" in x for x in report["blockers"]))

    def test_relabelled_index_id_does_not_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, _, index = case_data(root)
            index["planned_match_ids"] = ["substitute"]
            index["entries"][0]["match_id"] = "substitute"
            report = calculate(root, index)
            self.assertEqual(report["scored_matches"], 0)
            self.assertIsNone(report["metrics"])
            self.assertTrue(any("indexed_match_id_does_not_match_freeze" in x
                                for x in report["blockers"]))

    def test_standalone_strict_scoring_requires_raw_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder, outcome, raw, _ = case_data(root)
            with patch.object(archive, "now", return_value="2026-10-25T01:00:00Z"):
                with self.assertRaisesRegex(ValueError, "missing_raw_outcome_source_bytes"):
                    archive.score(folder, outcome, require_raw_evidence=True)
                result = archive.score(folder, outcome, raw_source=raw,
                                       require_raw_evidence=True)
            self.assertTrue(result["outcome_bytes_bound"])
            self.assertFalse(result["outcome_source_authenticated"])
            self.assertFalse(result["production_ready"])


if __name__ == "__main__":
    unittest.main()
