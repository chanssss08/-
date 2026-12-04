"""Synthetic contract tests; real HTTP source receipts remain unauthenticated."""
import json
import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts.understat_source_archive import merge_source_bodies
from scripts.m100_xg_source_integrity_gate import verify_local_xg


def build(root):
    root = Path(root)
    league, code, season = "england_premier_league", "EPL", 2026
    body = json.dumps({"dates": [{
        "id": "123", "isResult": True, "datetime": "2026-08-01 15:00:00",
        "h": {"title": "Home"}, "a": {"title": "Away"},
        "goals": {"h": "2", "a": "1"},
        "xG": {"h": "1.25", "a": "0.75"},
    }]}, separators=(",", ":")).encode()
    source = {
        "league_code": code, "league": league, "season_start_year": season,
        "url": f"https://understat.com/getLeagueData/{code}/{season}",
        "sha256": hashlib.sha256(body).hexdigest(),
        "source_bytes": len(body), "records_imported": 1, "status": "imported",
    }
    row = {
        "source": "Understat",
        "source_url": f"https://understat.com/league/{code}/{season}",
        "source_match_id": "123", "league": league, "season_start_year": season,
        "date": "2026-08-01", "home_team": "Home", "away_team": "Away",
        "home_goals": 2, "away_goals": 1, "home_xg": 1.25, "away_xg": 0.75,
    }
    xg = root / "understat_xg_2018_2026.jsonl"
    xg.write_text(json.dumps(row) + "\n", encoding="utf-8")
    manifest = {
        "dataset": xg.name,
        "scope": {"leagues": {code: league}, "seasons_start_year": [season]},
        "sources": [source], "records_imported": 1,
        "unique_source_match_ids": 1, "records_by_league": {league: 1},
        "records_by_season": {"2026": 1},
        "raw_response_bytes_archived": True,
        "raw_response_archive_manifest": "understat_source_archive_manifest.json",
        "raw_response_archive_coverage": {
            "archived_sources": 1, "expected_sources": 1, "all_sources_archived": True},
    }
    (root / "understat_xg_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8")
    (root / "current_season_xg_audit.json").write_text(json.dumps({
        "season_start_year": 2026, "required_leagues": {code: league},
        "records_by_league": {league: 1}, "new_total_rows": 1,
        "historical_prematch_availability_verified": False,
        "provider_identity_authenticated": False, "production_ready": False,
    }), encoding="utf-8")
    merge_source_bodies(root, [source], [row], [(source, body)])
    return xg


def check(root):
    return verify_local_xg(root, leagues={"EPL": "england_premier_league"}, years=(2026,))


class XGOriginalBytesGateTests(unittest.TestCase):
    def test_valid_local_bytes_remain_only_research(self):
        with tempfile.TemporaryDirectory() as temp:
            build(temp)
            result = check(temp)
            self.assertEqual(result["complete_source_bodies_verified"], 1)
            self.assertEqual(result["imported_rows_verified_against_source_bodies"], 1)
            self.assertFalse(result["source_identity_authenticated"])
            self.assertFalse(result["historical_prematch_availability_verified"])
            self.assertFalse(result["production_ready"])
            self.assertEqual(result["selection_recommendation"], "NO_CALL")

    def test_modified_xg_cannot_match_original_body(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build(temp)
            row = json.loads(path.read_text(encoding="utf-8"))
            row["home_xg"] = 3.9
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "imported_row_differs_from_source_body"):
                check(temp)

    def test_missing_source_bytes_cannot_pass_declared_full_coverage(self):
        with tempfile.TemporaryDirectory() as temp:
            build(temp)
            (Path(temp) / "understat_source_archive" / "EPL_2026.json.gz").unlink()
            with self.assertRaises(OSError):
                check(temp)

    def test_metadata_totals_and_scope_must_equal_real_rows(self):
        for field, change in (("records_imported", 2),
                              ("unique_source_match_ids", 2),
                              ("records_by_league", {"england_premier_league": 7}),
                              ("scope", {"leagues": {}, "seasons_start_year": [2026]})):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temp:
                build(temp)
                path = Path(temp) / "understat_xg_manifest.json"
                doc = json.loads(path.read_text())
                doc[field] = change
                path.write_text(json.dumps(doc))
                with self.assertRaisesRegex(ValueError, "manifest"):
                    check(temp)

    def test_duplicate_xg_id_and_duplicate_json_keys_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build(temp)
            original = path.read_text()
            path.write_text(original + original)
            with self.assertRaisesRegex(ValueError, "duplicate_or_out_of_scope_xg_row"):
                check(temp)
        with tempfile.TemporaryDirectory() as temp:
            build(temp)
            path = Path(temp) / "understat_xg_manifest.json"
            path.write_text('{"dataset":"x", "dataset":"y"}')
            with self.assertRaisesRegex(ValueError, "duplicate_json_key"):
                check(temp)

    def test_archive_row_metadata_and_false_auth_claims_fail_closed(self):
        for key, new_value, reason in (
                ("verified_imported_rows", 200,
                 "source_archive_metadata_disagrees_with_import_manifest"),
                ("source_authenticated", True,
                 "archive_cannot_assert_external_source_authentication")):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as temp:
                build(temp)
                path = Path(temp) / "understat_source_archive_manifest.json"
                doc = json.loads(path.read_text(encoding="utf-8"))
                if key == "verified_imported_rows":
                    doc["entries"][0][key] = new_value
                else:
                    doc[key] = new_value
                path.write_text(json.dumps(doc), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, reason):
                    check(temp)

    def test_stale_current_season_counts_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            build(temp)
            path = Path(temp) / "current_season_xg_audit.json"
            doc = json.loads(path.read_text())
            doc["records_by_league"] = {"england_premier_league": 100}
            path.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "current_season_xg_snapshot"):
                check(temp)


if __name__ == "__main__":
    unittest.main()
