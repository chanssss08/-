from __future__ import annotations

import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit_prediction_provenance.py"
SPEC = importlib.util.spec_from_file_location("audit_prediction_provenance", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class PredictionProvenanceTests(unittest.TestCase):
    def fixture(self):
        snapshot = b"verified pre-match input snapshot"
        rows = [{
            "match_id": "league-2025-26-001",
            "kickoff_utc": "2025-08-10T15:00:00Z",
            "predicted_at_utc": "2025-08-10T14:00:00Z",
            "probabilities": {"H": 0.5, "D": 0.25, "A": 0.25},
        }]
        payload = (json.dumps(rows[0], separators=(",", ":")) + "\n").encode()
        manifest = {
            "model_scope": "full_m99_engine",
            "model_commit_sha": "a" * 40,
            "predictions_frozen_before_results": True,
            "input_snapshot_file": "test_input_snapshot.json",
            "input_snapshot_sha256": hashlib.sha256(snapshot).hexdigest(),
            "frozen_at_utc": "2025-08-10T14:30:00Z",
            "prediction_count": 1,
            "predictions_sha256": hashlib.sha256(payload).hexdigest(),
        }
        return payload, manifest, snapshot

    def test_valid_snapshot_passes_structural_audit_with_warning(self):
        payload, manifest, snapshot = self.fixture()
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertEqual(report["status"], "PREDICTION_PROVENANCE_STRUCTURE_PASS_WITH_TRUST_LIMITATION")
        self.assertEqual(report["blockers"], [])
        self.assertTrue(report["warnings"])

    def test_missing_snapshot_is_blocked(self):
        report = MODULE.audit(None, None)
        self.assertEqual(report["status"], "PREDICTION_PROVENANCE_AUDIT_BLOCKED")
        self.assertIn("frozen full-M99 prediction JSONL is missing", report["blockers"])

    def test_missing_input_snapshot_digest_is_blocked(self):
        payload, manifest, snapshot = self.fixture()
        del manifest["input_snapshot_sha256"]
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertIn("manifest input_snapshot_sha256 must pin the exact pre-match input snapshot", report["blockers"])

    def test_prediction_after_kickoff_is_blocked(self):
        payload, manifest, snapshot = self.fixture()
        row = json.loads(payload)
        row["predicted_at_utc"] = "2025-08-10T15:01:00Z"
        payload = (json.dumps(row, separators=(",", ":")) + "\n").encode()
        manifest["predictions_sha256"] = hashlib.sha256(payload).hexdigest()
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("not before kickoff" in item for item in report["blockers"]))

    def test_hash_mismatch_is_blocked(self):
        payload, manifest, snapshot = self.fixture()
        manifest["predictions_sha256"] = "b" * 64
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertIn("prediction JSONL SHA-256 does not match manifest", report["blockers"])

    def test_outcome_leakage_is_blocked(self):
        payload, manifest, snapshot = self.fixture()
        row = json.loads(payload)
        row["actual"] = "H"
        payload = (json.dumps(row, separators=(",", ":")) + "\n").encode()
        manifest["predictions_sha256"] = hashlib.sha256(payload).hexdigest()
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("outcome field present" in item for item in report["blockers"]))


if __name__ == "__main__":
    unittest.main()
