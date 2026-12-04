import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import m100_prediction_archive as archive
from scripts.predeclare_m100_evidence_cohort import predeclare
from scripts.m100_release_gate import build as build_release_gate
from test_m100_engine import TARGET, envelope


NOW = "2026-10-24T00:00:00Z"
GIT_SHA = "a" * 40


def frozen_capsule(root, kickoff=None, match_id=None):
    data = envelope()
    data.pop("analysis_at_utc", None)
    if kickoff is not None:
        data["target"]["kickoff_utc"] = kickoff
        for claim in data["source_claims"]:
            if claim["field"] == "kickoff_utc":
                claim["value"] = kickoff
                claim["value_sha256"] = archive.digest(kickoff)
    if match_id is not None:
        data["target"]["match_id"] = match_id
        for claim in data["source_claims"]:
            if claim["field"] == "match_id":
                claim["value"] = match_id
                claim["value_sha256"] = archive.digest(match_id)
        for quote_group in data["market_quotes"].values():
            for quote in quote_group:
                quote["match_id"] = match_id
    with patch.object(archive, "now", return_value="2026-10-21T10:00:00Z"):
        folder = archive.freeze(data, root, model_commit_sha=GIT_SHA)
    return folder


def write_frozen_report(path, folder, match_id="target", kickoff=None, archive_verified=True):
    manifest_raw = (folder / "manifest.json").read_bytes()
    kickoff = kickoff or TARGET["kickoff_utc"]
    report = {
        "status": "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION",
        "production_ready": False,
        "m100_release_gate_remains_closed": True,
        "historical_source_original_raw_bytes_archived": archive_verified,
        "historical_source_archive_audit": {
            "status": "ALL_SOURCE_BODY_BYTES_VERIFIED" if archive_verified else "PARTIAL_SOURCE_BODY_ARCHIVE",
            "all_sources_archived": archive_verified,
            "archived_source_count": 45 if archive_verified else 5,
            "source_count": 45,
            "production_ready": False,
        },
        "github_run_id": "123456",
        "fixtures": [{
            "match_id": match_id,
            "espn_kickoff_utc": kickoff,
            "status": "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY",
            "real_forecast_frozen": True,
            "research_archive": folder.name,
            "manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
        }],
    }
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class PredeclaredM100EvidenceCohortTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.matches = self.root / "data" / "matches"
        self.matches.mkdir(parents=True)
        self.freeze_root = self.root / "forward_xg_research_freezes" / "freezes"
        self.freeze_root.mkdir(parents=True)
        self.evidence_root = self.matches / "m100_evidence_archives"
        self.index_path = self.matches / "m100_evidence_index.json"
        self.frozen_index = self.root / "forward_xg_research_freezes" / "frozen_research_index.json"
        self.folder = frozen_capsule(self.freeze_root)
        write_frozen_report(self.frozen_index, self.folder)

    def call_predeclare(self, **kwargs):
        args = dict(frozen_index=self.frozen_index, freeze_root=self.freeze_root,
                    evidence_root=self.evidence_root, index_path=self.index_path,
                    min_hours=2, at_time=NOW)
        args.update(kwargs)
        return predeclare(**args)

    def test_creates_fixed_future_only_cohort_with_verified_capsules(self):
        report = self.call_predeclare()
        self.assertEqual(report["status"], "PREDECLARED_FORWARD_RESEARCH_COHORT_PENDING_OUTCOMES")
        self.assertEqual(report["planned_matches"], 1)
        index = json.loads(self.index_path.read_bytes())
        self.assertEqual(index["planned_match_ids"], ["target"])
        entry = index["entries"][0]
        self.assertEqual(entry["archive"], f"m100_evidence_archives/{self.folder.name}")
        self.assertIsNone(entry["outcome"])
        self.assertIsNone(entry["outcome_raw"])
        self.assertFalse(index["production_ready"])
        self.assertFalse(index["source_identity_authenticated"])
        self.assertTrue((self.matches / entry["archive"] / "manifest.json").exists())

        gate = build_release_gate(self.matches)
        self.assertEqual(gate["planned_matches"], 1)
        self.assertEqual(gate["audited_archives"], 1)
        self.assertEqual(gate["pending_match_ids"], ["target"])
        self.assertEqual(gate["scored_matches"], 0)
        self.assertFalse(gate["production_gate_open"])
        self.assertNotIn("missing_or_invalid_m100_evidence_index", " ".join(gate["blockers"]))

    def test_no_fixture_inside_minimum_buffer_is_predeclared(self):
        report = self.call_predeclare(min_hours=40)
        self.assertEqual(report["status"], "NO_ELIGIBLE_FUTURE_FIXTURES")
        self.assertFalse(self.index_path.exists())
        self.assertFalse(self.evidence_root.exists())

    def test_existing_cohort_is_immutable_and_never_appends_later_fixtures(self):
        first = self.call_predeclare()
        original = self.index_path.read_bytes()
        second = self.call_predeclare()
        self.assertEqual(first["planned_matches"], second["planned_matches"])
        self.assertEqual(second["status"], "EXISTING_COHORT_FROZEN")
        self.assertEqual(self.index_path.read_bytes(), original)

    def test_existing_cohort_rejects_duplicate_archive_references(self):
        self.call_predeclare()
        index = json.loads(self.index_path.read_bytes())
        duplicate = dict(index["entries"][0])
        duplicate["match_id"] = "another-match"
        index["planned_match_ids"].append("another-match")
        index["entries"].append(duplicate)
        self.index_path.write_text(json.dumps(index), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate_evidence_archive_path"):
            self.call_predeclare()

    def test_incomplete_source_archive_cannot_start_a_cohort(self):
        write_frozen_report(self.frozen_index, self.folder, archive_verified=False)
        with self.assertRaisesRegex(ValueError, "complete_verified_historical_source_archive_required"):
            self.call_predeclare()
        self.assertFalse(self.index_path.exists())


if __name__ == "__main__":
    unittest.main()
