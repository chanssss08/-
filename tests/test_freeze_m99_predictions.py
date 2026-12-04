from __future__ import annotations
import importlib.util, json, unittest, sys
from pathlib import Path
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/freeze_m99_predictions.py"
sys.path.insert(0, str(SCRIPT.parent))
SPEC = importlib.util.spec_from_file_location("freeze_m99_predictions", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)

class FreezeM99PredictionsTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = b'{"fixtures":[{"match_id":"m1","home_team":"A","away_team":"B","odds_1x2":{"H":2.1,"D":3.2,"A":3.5}}]}'
        self.predictions = (json.dumps({"match_id":"m1","kickoff_utc":"2027-01-01T12:00:00Z",
            "predicted_at_utc":"2027-01-01T09:00:00Z","probabilities":{"H":0.5,"D":0.3,"A":0.2}}) + "\n").encode()
    def test_freeze_pins_hashes_and_count(self):
        manifest = MODULE.freeze(self.predictions,self.snapshot,"inputs.json","a"*40,"2027-01-01T10:00:00Z")
        self.assertEqual(manifest["prediction_count"],1)
        self.assertEqual(manifest["predictions_sha256"],MODULE.sha256(self.predictions))
        self.assertEqual(manifest["input_snapshot_sha256"],MODULE.sha256(self.snapshot))
    def test_freeze_rejects_outcome_leakage(self):
        row=json.loads(self.predictions.decode()); row["actual"]="H"
        with self.assertRaisesRegex(ValueError,"outcome leakage"):
            MODULE.freeze((json.dumps(row)+"\n").encode(),self.snapshot,"inputs.json","a"*40,"2027-01-01T10:00:00Z")
    def test_freeze_rejects_after_kickoff_timestamp(self):
        with self.assertRaisesRegex(ValueError,"before kickoff"):
            MODULE.freeze(self.predictions,self.snapshot,"inputs.json","a"*40,"2027-01-01T13:00:00Z")
    def test_freeze_rejects_empty_input_snapshot(self):
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            MODULE.freeze(self.predictions, b"  ", "inputs.json", "a"*40, "2027-01-01T10:00:00Z")

    def test_freeze_rejects_non_json_input_snapshot(self):
        with self.assertRaisesRegex(ValueError, "valid UTF-8 JSON"):
            MODULE.freeze(self.predictions, b"not-json", "inputs.json", "a"*40, "2027-01-01T10:00:00Z")

    def test_freeze_rejects_empty_json_input_snapshot(self):
        with self.assertRaisesRegex(ValueError, "non-empty JSON object or array"):
            MODULE.freeze(self.predictions, b"{}", "inputs.json", "a"*40, "2027-01-01T10:00:00Z")

    def test_freeze_rejects_duplicate_match_ids(self):
        with self.assertRaisesRegex(ValueError, "duplicate match_id"):
            MODULE.freeze(self.predictions + self.predictions, self.snapshot, "inputs.json", "a"*40, "2027-01-01T10:00:00Z")

    def test_freeze_rejects_invalid_probability_sum(self):
        row = json.loads(self.predictions.decode())
        row["probabilities"] = {"H": 0.6, "D": 0.3, "A": 0.2}
        with self.assertRaisesRegex(ValueError, "do not sum to 1"):
            MODULE.freeze((json.dumps(row) + "\n").encode(), self.snapshot, "inputs.json", "a"*40, "2027-01-01T10:00:00Z")

    def test_freeze_rejects_unpinned_model_revision(self):
        with self.assertRaisesRegex(ValueError,"full 40-character"):
            MODULE.freeze(self.predictions,self.snapshot,"inputs.json","main","2027-01-01T10:00:00Z")

    def test_manifest_commit_must_match_checked_out_revision(self):
        commit = "a" * 40
        MODULE.verify_model_commit_is_current(commit, commit.upper())
        with self.assertRaisesRegex(ValueError, "does not match"):
            MODULE.verify_model_commit_is_current(commit, "b" * 40)
        with self.assertRaisesRegex(ValueError, "cannot determine current"):
            MODULE.verify_model_commit_is_current(commit, "")
if __name__ == "__main__":
    unittest.main()
