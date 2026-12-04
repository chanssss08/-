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


def evidence(rows=None, *, frozen="2025-08-01T10:00:00Z", predictions_frozen=True):
    snapshot = b"verified pre-match input snapshot"
    default_rows = [{
        "match_id": "match-1",
        "kickoff_utc": "2025-08-01T12:00:00Z",
        "predicted_at_utc": "2025-08-01T09:55:00Z",
        "probabilities": {"H": 0.5, "D": 0.3, "A": 0.2},
    }]
    chosen_rows = rows if rows is not None else default_rows
    payload = ("\n".join(json.dumps(row, sort_keys=True) for row in chosen_rows) + "\n").encode("utf-8")
    manifest = {
        "model_scope": "full_m99_engine",
        "model_commit_sha": "a" * 40,
        "predictions_frozen_before_results": predictions_frozen,
        "input_snapshot_file": "test_input_snapshot.json",
        "input_snapshot_sha256": hashlib.sha256(snapshot).hexdigest(),
        "frozen_at_utc": frozen,
        "predictions_sha256": hashlib.sha256(payload).hexdigest(),
        "prediction_count": len(chosen_rows),
    }
    return payload, manifest, snapshot


class PredictionProvenanceAuditTests(unittest.TestCase):
    def test_valid_structure_passes_with_trust_limitation(self):
        payload, manifest, snapshot = evidence()
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertEqual(report["status"], "PREDICTION_PROVENANCE_STRUCTURE_PASS_WITH_TRUST_LIMITATION")
        self.assertEqual(report["blockers"], [])
        self.assertTrue(report["warnings"])

    def test_extra_probability_class_is_rejected(self):
        row = {"match_id": "match-1", "kickoff_utc": "2025-08-01T12:00:00Z",
               "predicted_at_utc": "2025-08-01T09:55:00Z",
               "probabilities": {"H": 0.5, "D": 0.3, "A": 0.2, "OTHER": 0.0}}
        payload, manifest, snapshot = evidence([row])
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("exactly H, D, A" in item for item in report["blockers"]))

    def test_invalid_utf8_snapshot_is_blocked_without_crashing(self):
        _, manifest, snapshot = evidence()
        report = MODULE.audit(b"\xff\xfe", manifest, snapshot)
        self.assertTrue(any("not valid UTF-8" in item for item in report["blockers"]))

    def test_missing_snapshot_is_blocked(self):
        report = MODULE.audit(None, None)
        self.assertEqual(report["status"], "PREDICTION_PROVENANCE_AUDIT_BLOCKED")
        self.assertTrue(any("JSONL is missing" in item for item in report["blockers"]))

    def test_outcome_leakage_is_blocked(self):
        row = {"match_id": "match-1", "kickoff_utc": "2025-08-01T12:00:00Z",
               "predicted_at_utc": "2025-08-01T09:55:00Z",
               "probabilities": {"H": 0.5, "D": 0.3, "A": 0.2}, "actual": "H"}
        payload, manifest, snapshot = evidence([row])
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("outcome field present" in item for item in report["blockers"]))

    def test_prediction_after_kickoff_is_blocked(self):
        row = {"match_id": "match-1", "kickoff_utc": "2025-08-01T12:00:00Z",
               "predicted_at_utc": "2025-08-01T12:01:00Z",
               "probabilities": {"H": 0.5, "D": 0.3, "A": 0.2}}
        payload, manifest, snapshot = evidence([row])
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("not before kickoff" in item for item in report["blockers"]))

    def test_prediction_hash_mismatch_is_blocked(self):
        payload, manifest, snapshot = evidence()
        manifest["predictions_sha256"] = "c" * 64
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("prediction JSONL SHA-256 does not match" in item for item in report["blockers"]))

    def test_input_snapshot_hash_mismatch_is_blocked(self):
        payload, manifest, snapshot = evidence()
        report = MODULE.audit(payload, manifest, snapshot + b"tampered")
        self.assertTrue(any("input snapshot SHA-256 does not match" in item for item in report["blockers"]))

    def test_missing_input_snapshot_is_blocked(self):
        payload, manifest, snapshot = evidence()
        report = MODULE.audit(payload, manifest, None)
        self.assertTrue(any("input snapshot file is missing" in item for item in report["blockers"]))

    def test_missing_freeze_attestation_is_blocked(self):
        payload, manifest, snapshot = evidence(predictions_frozen=False)
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("does not attest predictions frozen before results" in item for item in report["blockers"]))

    def test_missing_input_snapshot_digest_is_blocked(self):
        payload, manifest, snapshot = evidence()
        manifest.pop("input_snapshot_sha256")
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("input_snapshot_sha256 must pin" in item for item in report["blockers"]))

    def test_path_traversal_in_snapshot_filename_is_blocked(self):
        payload, manifest, snapshot = evidence()
        manifest["input_snapshot_file"] = "../outside.json"
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("safe filename" in item for item in report["blockers"]))

    def test_invalid_utf8_prediction_file_is_blocked(self):
        _, manifest, snapshot = evidence()
        report = MODULE.audit(b"\xff\xfe", manifest, snapshot)
        self.assertTrue(any("not valid UTF-8" in item for item in report["blockers"]))

    def test_freeze_time_after_kickoff_is_blocked(self):
        payload, manifest, snapshot = evidence(frozen="2025-08-01T13:00:00Z")
        report = MODULE.audit(payload, manifest, snapshot)
        self.assertTrue(any("freeze time is not before kickoff" in item for item in report["blockers"]))


if __name__ == "__main__":
    unittest.main()
