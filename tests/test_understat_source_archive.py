import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.understat_source_archive import (
    ARCHIVE_MANIFEST, merge_source_bodies, verify_source_archive, verify_source_body,
)


def fixture(code, season, identifier, home, away, date):
    body = json.dumps({
        "dates": [{
            "id": identifier, "isResult": True, "datetime": date + " 15:00:00",
            "h": {"title": home}, "a": {"title": away},
            "goals": {"h": "2", "a": "1"}, "xG": {"h": "1.2345678", "a": "0.75"},
        }]
    }, separators=(",", ":"), ensure_ascii=False).encode()
    source = {
        "league_code": code, "league": code.lower(), "season_start_year": season,
        "url": f"https://understat.com/getLeagueData/{code}/{season}",
        "sha256": hashlib.sha256(body).hexdigest(), "source_bytes": len(body),
        "records_imported": 1, "status": "imported",
    }
    row = {
        "source": "Understat", "source_url": f"https://understat.com/league/{code}/{season}", "source_match_id": identifier,
        "league": source["league"], "season_start_year": season, "date": date,
        "home_team": home, "away_team": away, "home_goals": 2, "away_goals": 1,
        "home_xg": 1.234568, "away_xg": 0.75,
    }
    return source, body, row


class UnderstatSourceArchiveTests(unittest.TestCase):
    def test_partial_then_complete_archive_binds_bytes_and_rows(self):
        s1, b1, r1 = fixture("EPL", 2025, "101", "Home", "Away", "2025-08-01")
        s2, b2, r2 = fixture("EPL", 2026, "202", "Home2", "Away2", "2026-08-01")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            partial = merge_source_bodies(root, [s1, s2], [r1, r2], [(s1, b1)])
            self.assertFalse(partial["all_sources_archived"])
            audit = verify_source_archive(root, [s1, s2], [r1, r2])
            self.assertEqual(audit["archived_source_count"], 1)
            self.assertEqual(audit["verified_imported_rows"], 1)
            complete = merge_source_bodies(root, [s1, s2], [r1, r2], [(s2, b2)])
            self.assertTrue(complete["all_sources_archived"])
            audit = verify_source_archive(root, [s1, s2], [r1, r2], require_all=True)
            self.assertEqual(audit["coverage"], 1.0)
            self.assertEqual(audit["verified_imported_rows"], 2)
            packed = root / "understat_source_archive" / "EPL_2025.json.gz"
            self.assertEqual(gzip.decompress(packed.read_bytes()), b1)

    def test_tampered_archive_bytes_are_rejected(self):
        source, body, row = fixture("EPL", 2025, "101", "Home", "Away", "2025-08-01")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            merge_source_bodies(root, [source], [row], [(source, body)])
            path = root / "understat_source_archive" / "EPL_2025.json.gz"
            path.write_bytes(path.read_bytes() + b"tamper")
            with self.assertRaisesRegex(ValueError, "compressed_source_archive_hash_or_size_mismatch"):
                verify_source_archive(root, [source], [row], require_all=True)

    def test_manifest_hash_mismatch_is_rejected_before_archive_write(self):
        source, body, row = fixture("EPL", 2025, "101", "Home", "Away", "2025-08-01")
        source["sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "source_body_hash_or_size_mismatch"):
                merge_source_bodies(Path(tmp), [source], [row], [(source, body)])

    def test_source_payload_must_match_extracted_xg(self):
        source, body, row = fixture("EPL", 2025, "101", "Home", "Away", "2025-08-01")
        row["home_xg"] = 9.0
        with self.assertRaisesRegex(ValueError, "imported_row_differs_from_source_body"):
            verify_source_body(source, body, [row])

    def test_incomplete_source_manifest_cannot_claim_full_coverage(self):
        source, body, row = fixture("EPL", 2025, "101", "Home", "Away", "2025-08-01")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = merge_source_bodies(
                root, [source], [row], [(source, body)], expected_source_count=2)
            self.assertFalse(archive["all_sources_archived"])
            self.assertIn("SOURCE_MANIFEST_ENTRIES_MISSING:1", archive["missing_sources"])
            audit = verify_source_archive(root, [source], [row], expected_source_count=2)
            self.assertFalse(audit["all_sources_archived"])
            self.assertEqual(audit["coverage"], 0.5)
            with self.assertRaisesRegex(ValueError, "understat_source_archive_incomplete"):
                verify_source_archive(root, [source], [row], require_all=True, expected_source_count=2)

    def test_required_complete_archive_blocks_partial_coverage(self):
        s1, b1, r1 = fixture("EPL", 2025, "101", "Home", "Away", "2025-08-01")
        s2, b2, r2 = fixture("EPL", 2026, "202", "Home2", "Away2", "2026-08-01")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            merge_source_bodies(root, [s1, s2], [r1, r2], [(s1, b1)])
            with self.assertRaisesRegex(ValueError, "understat_source_archive_incomplete"):
                verify_source_archive(root, [s1, s2], [r1, r2], require_all=True)


if __name__ == "__main__":
    unittest.main()
