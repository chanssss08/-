"""Frozen M100 source capsules survive upgrades without executing old Python."""
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import m100_prediction_archive as archive
from scripts.m100_source_bundle import build_bundle, verify_bundle
from test_m100_engine import envelope


def make_freeze(root):
    data = envelope()
    del data["analysis_at_utc"]
    with patch.object(archive, "now", side_effect=["2026-10-21T10:00:00Z", "2026-10-21T10:00:01Z"]):
        return archive.freeze(data, root, model_commit_sha="a" * 40)


class FrozenSourceCapsuleTests(unittest.TestCase):
    def test_standalone_source_bundle_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.py").write_bytes(b"a = 1\\n")
            (root / "package").mkdir()
            (root / "package" / "feature.py").write_bytes(b"x = 'y'\\n")
            hashes = {
                "main.py": hashlib.sha256((root/"main.py").read_bytes()).hexdigest(),
                "package/feature.py": hashlib.sha256((root/"package/feature.py").read_bytes()).hexdigest(),
            }
            first = build_bundle(root, hashes)
            second = build_bundle(root, hashes)
            self.assertEqual(first, second)
            report = verify_bundle(first, hashes)
            self.assertEqual(report["source_file_count"], 2)
            self.assertTrue(report["source_bytes_verified"])
            self.assertFalse(report["independent_commit_or_timestamp_attestation"])

    def test_cannot_archive_path_traversal_absolute_or_non_python(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("../outside.py", "/abs.py", "package/../x.py", "x//z.py",
                         "non-python.txt", "x\\\\evil.py"):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    build_bundle(tmp, {name: "a"*64})

    def test_source_modified_after_fingerprint_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "m.py")
            path.write_bytes(b"old\\n")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            path.write_bytes(b"new\\n")
            with self.assertRaisesRegex(ValueError, "source_changed"):
                build_bundle(tmp, {"m.py": digest})

    def test_source_capsule_is_stored_and_recomputed_under_current_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            manifest = json.loads((folder / "manifest.json").read_bytes())
            self.assertEqual(manifest["schema_version"], 2)
            self.assertTrue(manifest["source_code_archived"])
            self.assertIn("source_code.zip", manifest["file_sha256"])
            report = archive.audit(folder)
            self.assertEqual(report["issues"], [])
            self.assertTrue(report["source_snapshot_bytes_verified"])
            self.assertGreater(report["source_file_count_in_capsule"], 10)
            self.assertEqual(report["replay_verification"], "RECOMPUTED_CURRENT_CODE")
            self.assertTrue(report["frozen_prediction_recomputed_with_current_code"])
            self.assertFalse(report["external_timestamp_verified"])

    def test_new_code_does_not_destroy_old_frozen_source_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            new_source_map = {"future-model.py": "0" * 64}
            with patch.object(archive, "source_hashes", return_value=new_source_map):
                report = archive.audit(folder)
            self.assertEqual(report["issues"], [])
            self.assertEqual(report["replay_verification"], "SKIPPED_CURRENT_CODE_CHANGED")
            self.assertTrue(report["source_snapshot_bytes_verified"])
            self.assertFalse(report["frozen_prediction_recomputed_with_current_code"])
            self.assertFalse(report["production_ready"])
            self.assertFalse(report["captured_code_executed"])

    def test_cross_version_score_is_research_only_with_explicit_unreplayed_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            source = archive.encoded({**envelope()["target"], "completed": True,
                                       "home_goals": 1, "away_goals": 0})
            outcome = {**envelope()["target"], "completed": True,
                       "home_goals": 1, "away_goals": 0,
                       "source_body_sha256": archive.digest(source),
                       "retrieved_at_utc": "2026-10-25T00:00:00Z",
                       "source_url": "https://source.example/result"}
            with patch.object(archive, "source_hashes", return_value={"future-model.py": "0"*64}), (
                    patch.object(archive, "now", return_value="2026-10-25T01:00:00Z")):
                scored = archive.score(folder, outcome, raw_source=source, require_raw_evidence=True)
            self.assertTrue(scored["source_snapshot_bytes_verified"])
            self.assertEqual(scored["replay_verification"], "SKIPPED_CURRENT_CODE_CHANGED")
            self.assertFalse(scored["frozen_prediction_recomputed_with_current_code"])
            self.assertTrue(scored["outcome_bytes_bound"])
            self.assertFalse(scored["production_ready"])

    def test_deleted_source_capsule_blocks_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            (folder / "source_code.zip").unlink()
            self.assertEqual(archive.audit(folder)["status"], "BLOCKED")

    def test_tampered_zip_without_manifest_rehash_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            (folder / "source_code.zip").write_bytes(b"fake zip")
            self.assertIn("source_code.zip_hash_mismatch", archive.audit(folder)["issues"])

    def test_modified_member_even_with_rehashed_zip_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            zipped = folder / "source_code.zip"
            with zipfile.ZipFile(io.BytesIO(zipped.read_bytes())) as before:
                source = [(n, before.read(n)) for n in before.namelist()]
            self.assertGreater(len(source), 1)
            source[0] = (source[0][0], source[0][1] + b"\\n# forged source")
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as after:
                for n, payload in source:
                    after.writestr(n, payload)
            zipped.write_bytes(buffer.getvalue())
            mp = folder / "manifest.json"
            manifest = json.loads(mp.read_bytes())
            manifest["file_sha256"]["source_code.zip"] = archive.digest(zipped.read_bytes())
            mp.write_bytes(archive.encoded(manifest))
            issues = archive.audit(folder)["issues"]
            self.assertTrue(any("source_bundle_member_sha256_mismatch" in x for x in issues))
            self.assertEqual(archive.audit(folder)["status"], "BLOCKED")

    def test_duplicate_source_member_in_zip_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            content = io.BytesIO()
            with zipfile.ZipFile(content, "w", compression=zipfile.ZIP_DEFLATED) as f:
                f.writestr("a.py", b"1")
                f.writestr("a.py", b"1")
            digest = hashlib.sha256(b"1").hexdigest()
            with self.assertRaisesRegex(ValueError, "source_bundle_member_count_mismatch|duplicate_source_bundle_member"):
                verify_bundle(content.getvalue(), {"a.py": digest})

    def test_wrong_source_digest_map_rejected_even_if_zip_hash_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            mp = folder / "manifest.json"
            manifest = json.loads(mp.read_bytes())
            manifest["source_sha256"] = {}
            mp.write_bytes(archive.encoded(manifest))
            self.assertTrue(any("source_snapshot_mismatch" in x for x in archive.audit(folder)["issues"]))

    def test_rehashed_predictions_cannot_pass_same_version_recomputation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            mp = folder / "manifest.json"
            payload = folder / "prediction.json"
            p = json.loads(payload.read_bytes())
            p["research_forecast"]["probabilities"] = {"H": 0.97, "D": 0.02, "A": 0.01}
            payload.write_bytes(archive.encoded(p))
            m = json.loads(mp.read_bytes())
            m["file_sha256"]["prediction.json"] = archive.digest(payload.read_bytes())
            mp.write_bytes(archive.encoded(m))
            self.assertIn("recomputed_prediction_mismatch", archive.audit(folder)["issues"])

    def test_existing_legacy_v1_archive_retains_strict_current_code_requirement(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            mp = folder / "manifest.json"
            m = json.loads(mp.read_bytes())
            m["schema_version"] = 1
            del m["file_sha256"]["source_code.zip"]
            (folder / "source_code.zip").unlink()
            mp.write_bytes(archive.encoded(m))
            current = archive.audit(folder)
            self.assertEqual(current["issues"], [])
            self.assertEqual(current["replay_verification"], "RECOMPUTED_CURRENT_CODE")
            with patch.object(archive, "source_hashes", return_value={"simulated-future-code.py": "1"*64}):
                updated = archive.audit(folder)
            self.assertIn("source_snapshot_mismatch", updated["issues"])

    def test_claiming_old_model_version_remains_unattested(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = make_freeze(tmp)
            mp = folder / "manifest.json"
            m = json.loads(mp.read_bytes())
            m["model_version"] = "M100.0.1"
            mp.write_bytes(archive.encoded(m))
            report = archive.audit(folder)
            self.assertFalse(report["external_timestamp_verified"])
            self.assertTrue(report["source_snapshot_bytes_verified"])
            self.assertEqual(report["issues"], [])
            m["model_version"] = "untrusted-random"
            mp.write_bytes(archive.encoded(m))
            self.assertIn("model_version_mismatch", archive.audit(folder)["issues"])


if __name__ == "__main__":
    unittest.main()
