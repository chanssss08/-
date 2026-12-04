"""Real prospective frozen research inputs: exact teams, archived xG, no made-up stats."""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.import_understat_xg import norm_team
from scripts.m100_forward_research_freeze import (
    _validate_manifest, _eligible_input, run_prospective_research, ESPN_TO_XG
)
from scripts import m100_prediction_archive as archive

NOW = "2026-10-23T12:00:00Z"
FUTURE = "2026-10-24T15:00:00Z"
LEAGUE = "england_premier_league"
HASH_2025 = "a" * 64
HASH_2026 = "b" * 64
GIT_SHA = "c" * 40


def row(i, season, *, home=None, away=None):
    d = date(season, 1, 1) + timedelta(days=i)
    home = home or ("Home FC" if i % 2 == 0 else f"Other Home {i}")
    away = away or ("Away FC" if i % 2 == 0 else f"Other Away {i}")
    return {
        "source": "Understat", "source_url": f"https://understat.com/league/EPL/{season}",
        "source_match_id": f"{season}-{i}", "league": LEAGUE,
        "season_start_year": season, "date": d.isoformat(),
        "home_team": home, "away_team": away,
        "home_team_key": norm_team(home), "away_team_key": norm_team(away),
        "home_goals": i % 3, "away_goals": (i + 1) % 3,
        "home_xg": 1.25+(i % 3)*0.1, "away_xg": 0.85+(i % 2)*0.1,
        "fetched_at_utc": "2026-10-21T08:00:00Z",
    }


def sample_data():
    rows = [row(i, 2025) for i in range(60)]
    rows.extend([
        row(270, 2026, home="Home FC", away="2026 Opponent"),
        row(271, 2026, home="2026 Opponent", away="Away FC"),
    ])
    src = []
    for season, sha, count in ((2025, HASH_2025, 60), (2026, HASH_2026, 2)):
        src.append({
            "status": "imported", "league_code": "EPL", "league": LEAGUE,
            "season_start_year": season,
            "url": f"https://understat.com/getLeagueData/EPL/{season}",
            "sha256": sha, "records_imported": count,
        })
    manifest = {"source_project": "Understat", "raw_response_bytes_archived": False,
                "records_imported": len(rows), "scope": {"seasons_start_year": [2025, 2026], "leagues": {"EPL": LEAGUE}},
                "sources": src}
    return rows, manifest


def upcoming(*, home="Home FC", away="Away FC", league="eng.1",
             kickoff=FUTURE, mid=None, source_sha=None):
    return {
        "match_id": mid or f"espn:{league}:999", "competition": "Premier League",
        "kickoff_utc": kickoff,
        "home_team": {"id": "123", "name": home},
        "away_team": {"id": "456", "name": away},
        "observations": [{
            "raw_capture_dir": "captures/espn-abc", "retrieved_at_utc": "2026-10-23T11:00:00Z",
            "raw_body_sha256": source_sha or "a"*64,
        }],
    }


def index(fixtures=None, *, collected="2026-10-23T11:00:00Z"):
    return {
        "status": "ALL_REQUESTED_SNAPSHOTS_CAPTURED_RESEARCH_ONLY",
        "production_ready": False, "forecast_count": 0,
        "verified_prematch_fixture_consensus": False,
        "collection_started_utc": collected,
        "fixtures": [upcoming()] if fixtures is None else fixtures,
        "source_captures": [{"raw_body_sha256": "a"*64}],
    }


def fake_freeze(envelope, root, *, model_commit_sha):
    assert envelope["target"]["match_id"].startswith("espn:")
    assert model_commit_sha == GIT_SHA
    assert envelope["research_source_notes"]["production_ready"] is False
    assert envelope["market_quotes"]["1x2"] == []
    assert "analysis_at_utc" not in envelope
    return Path(root) / "fake-research-freeze"


class RealXgForwardBridgeTests(unittest.TestCase):
    def test_valid_real_schema_produces_only_measured_xg_research_input(self):
        rows, manifest = sample_data()
        selected = _validate_manifest(manifest, rows)
        e, err = _eligible_input(upcoming(), selected, at_time=datetime.fromisoformat(
            NOW.replace("Z", "+00:00")))
        self.assertIsNone(err)
        self.assertEqual(e["target"]["competition"], LEAGUE)
        self.assertEqual(e["target"]["home_team"], "home")
        self.assertEqual(e["target"]["away_team"], "away")
        self.assertTrue(all(r["completed"] is True and r["source_body_sha256"] in
                            (HASH_2025, HASH_2026) for r in e["history"]))
        self.assertTrue(all(r["date"] < "2026-10-23" for r in e["history"]))
        self.assertFalse(e["research_source_notes"]["historical_source_raw_bytes_retained"])
        self.assertEqual(e["source_claims"], [])
        self.assertEqual(e["market_quotes"]["1x2"], [])

    def test_real_frozen_research_archive_is_audited_end_to_end(self):
        rows, manifest = sample_data()
        with tempfile.TemporaryDirectory() as d:
            with patch.object(archive, "now", side_effect=[
                "2026-10-23T12:00:00Z", "2026-10-23T12:00:01Z"]):
                report = run_prospective_research(index(), manifest, rows,
                    archive_root=Path(d), model_commit_sha=GIT_SHA, at_time=NOW)
            self.assertEqual(report["frozen_research_forecasts"], 1, report["fixtures"])
            self.assertEqual(report["auto_scored_matches"], 0)
            self.assertFalse(report["production_ready"])
            item = report["fixtures"][0]
            self.assertEqual(item["status"], "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY")
            self.assertEqual(item["direction"], "NO_CALL")
            frozen = Path(d) / item["research_archive"]
            check = archive.audit(frozen)
            self.assertEqual(check["issues"], [])
            self.assertTrue(check["source_snapshot_bytes_verified"])
            research = json.loads((frozen / "prediction.json").read_bytes())
            self.assertEqual(research["status"], "RESEARCH_ANALYZED")
            self.assertEqual(research["direction"], "NO_CALL")
            self.assertFalse(research["production_ready"])
            self.assertIsNone(research["market_comparison"]["1x2"])

    def test_missing_current_season_club_blocks_without_fabrication(self):
        rows, manifest = sample_data()
        report = run_prospective_research(
            index([upcoming(home="Different Promoted FC")]), manifest, rows,
            archive_root="unused", model_commit_sha=GIT_SHA,
            at_time=NOW, freeze_fn=fake_freeze)
        self.assertEqual(report["frozen_research_forecasts"], 0)
        self.assertEqual(report["fixtures"][0]["reason"],
                         "INSUFFICIENT_DATA_CURRENT_SEASON_CLUB_IDENTITY")
        self.assertEqual(report["fixtures"][0]["direction"], "NO_CALL")

    def test_missing_league_xg_does_not_skip_fixture_row(self):
        rows, manifest = sample_data()
        fixtures = [upcoming(league="por.1", mid="espn:por.1:999")]
        report = run_prospective_research(
            index(fixtures), manifest, rows, archive_root="unused",
            model_commit_sha=GIT_SHA, at_time=NOW, freeze_fn=fake_freeze)
        self.assertEqual(report["planned_fixtures_observed"], 1)
        self.assertEqual(report["fixtures"][0]["reason"], "LEAGUE_NOT_COVERED_BY_XG_ARCHIVE")
        self.assertEqual(report["frozen_research_forecasts"], 0)

    def test_no_source_archive_means_no_false_source_attestation(self):
        rows, manifest = sample_data()
        report = run_prospective_research(
            index(), manifest, rows, archive_root="unused",
            model_commit_sha=GIT_SHA, at_time=NOW, freeze_fn=fake_freeze)
        self.assertEqual(report["frozen_research_forecasts"], 1)
        self.assertFalse(report["historical_source_original_raw_bytes_archived"])
        self.assertFalse(report["predictive_model_calibrated_on_independent_holdout"])
        self.assertFalse(report["external_fixture_source_authenticated"])
        self.assertTrue(report["m100_release_gate_remains_closed"])
        self.assertFalse(report["predeclared_untouched_cohort"])

    def test_manifest_cannot_claim_archived_bytes_without_verifier(self):
        rows, manifest = sample_data()
        manifest["raw_response_bytes_archived"] = True
        with self.assertRaisesRegex(ValueError, "raw_source_archive_must_be_verified_before_use"):
            _validate_manifest(manifest, rows)
        selected = _validate_manifest(manifest, rows, archive_verified=True)
        self.assertEqual(len(selected[LEAGUE]), len(rows))

    def test_verified_archive_status_is_propagated_but_not_production_promotion(self):
        rows, manifest = sample_data()
        manifest["raw_response_bytes_archived"] = True
        status = {
            "status": "ALL_SOURCE_BODY_BYTES_VERIFIED", "archived_source_count": 2,
            "source_count": 2, "coverage": 1.0, "all_sources_archived": True,
            "verified_imported_rows": len(rows), "production_ready": False,
        }
        report = run_prospective_research(
            index(), manifest, rows, archive_root="unused", model_commit_sha=GIT_SHA,
            at_time=NOW, freeze_fn=fake_freeze, archive_verified=True,
            source_archive_status=status)
        self.assertTrue(report["historical_source_original_raw_bytes_archived"])
        self.assertEqual(report["historical_source_archive_audit"]["coverage"], 1.0)
        self.assertFalse(report["production_ready"])
        self.assertTrue(report["m100_release_gate_remains_closed"])
        self.assertTrue(report["fixtures"][0]["historical_xg_original_bytes_verified"])

    def test_modified_manifest_digest_blocks_full_acquisition(self):
        rows, manifest = sample_data()
        manifest["sources"][0]["sha256"] = "not-a-sha"
        with self.assertRaisesRegex(ValueError, "invalid_or_duplicate_xg_source_receipt"):
            _validate_manifest(manifest, rows)

    def test_archive_row_count_or_source_count_mismatch_is_fatal(self):
        rows, manifest = sample_data()
        with self.assertRaises(ValueError):
            _validate_manifest(manifest, rows[:-1])
        manifest["sources"][0]["records_imported"] = 59
        with self.assertRaisesRegex(ValueError, "count_mismatch"):
            _validate_manifest(manifest, rows)

    def test_duplicate_source_match_and_fixture_blocked(self):
        rows, manifest = sample_data()
        manifest["records_imported"] += 1
        rows.append(dict(rows[0]))
        manifest["sources"][0]["records_imported"] += 1
        with self.assertRaises(ValueError):
            _validate_manifest(manifest, rows)

    def test_false_xg_or_boolean_is_not_used(self):
        for bad in (True, -1.0, float("nan"), None):
            with self.subTest(bad=bad):
                rows, manifest = sample_data()
                rows[0]["home_xg"] = bad
                with self.assertRaisesRegex(ValueError, "invalid_real_measured_xg"):
                    _validate_manifest(manifest, rows)

    def test_cannot_backdate_unpublished_data(self):
        rows, manifest = sample_data()
        rows[0]["fetched_at_utc"] = "2024-01-01T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "invalid_historical_xg_capture_time"):
            _validate_manifest(manifest, rows)

    def test_future_fetched_rows_are_excluded_not_backfilled(self):
        rows, manifest = sample_data()
        rows[1]["fetched_at_utc"] = "2026-10-24T10:00:00Z"
        selected = _validate_manifest(manifest, rows)
        e, reason = _eligible_input(upcoming(), selected, at_time=datetime.fromisoformat(
            NOW.replace("Z", "+00:00")))
        self.assertIsNone(reason)
        self.assertTrue(all(r["match_id"] != "understat:2025-1" for r in e["history"]))

    def test_stale_forward_index_blocks_batch(self):
        rows, manifest = sample_data()
        with self.assertRaisesRegex(ValueError, "stale_or_postdated"):
            run_prospective_research(
                index(collected="2026-10-20T11:00:00Z"), manifest, rows,
                archive_root="unused", model_commit_sha=GIT_SHA,
                at_time=NOW, freeze_fn=fake_freeze)

    def test_postkickoff_target_never_frozen(self):
        rows, manifest = sample_data()
        report = run_prospective_research(
            index([upcoming(kickoff="2026-10-23T11:55:00Z")]),
            manifest, rows, archive_root="unused",
            model_commit_sha=GIT_SHA, at_time=NOW, freeze_fn=fake_freeze)
        self.assertEqual(report["frozen_research_forecasts"], 0)
        self.assertEqual(report["fixtures"][0]["reason"], "RESEARCH_FREEZE_BLOCKED")

    def test_conflicting_espn_identity_no_direction(self):
        rows, manifest = sample_data()
        item = upcoming()
        item["away_team"]["id"] = item["home_team"]["id"]
        report = run_prospective_research(
            index([item]), manifest, rows, archive_root="unused",
            model_commit_sha=GIT_SHA, at_time=NOW, freeze_fn=fake_freeze)
        self.assertEqual(report["fixtures"][0]["direction"], "NO_CALL")
        self.assertEqual(report["frozen_research_forecasts"], 0)

    def test_duplicate_future_id_is_rejected_not_counted_twice(self):
        rows, manifest = sample_data()
        with self.assertRaisesRegex(ValueError, "duplicate_or_missing_upcoming_fixture_id"):
            run_prospective_research(index([upcoming(), upcoming()]), manifest, rows,
                archive_root="unused", model_commit_sha=GIT_SHA,
                at_time=NOW, freeze_fn=fake_freeze)

    def test_history_2025_2026_only_not_old_and_synthetic_imputation(self):
        rows, manifest = sample_data()
        older = row(4, 2024, home="Home FC", away="Away FC")
        # Additional season must have an explicit archive source receipt.
        rows.append(older)
        manifest["records_imported"] += 1
        manifest["scope"]["seasons_start_year"] = [2024, 2025, 2026]
        manifest["sources"].append({
            "status": "imported", "league_code": "EPL", "league": LEAGUE,
            "season_start_year": 2024, "url": "https://understat.com/getLeagueData/EPL/2024",
            "sha256": "d"*64, "records_imported": 1})
        selected = _validate_manifest(manifest, rows)
        e, reason = _eligible_input(upcoming(), selected, at_time=datetime.fromisoformat(
            NOW.replace("Z", "+00:00")))
        self.assertIsNone(reason)
        self.assertTrue(all(r["match_id"] != "understat:2024-4" for r in e["history"]))

    def test_supported_top_five_only_and_no_invalid_alias_guess(self):
        self.assertEqual(len(ESPN_TO_XG), 5)
        self.assertNotIn("por.1", ESPN_TO_XG)
        self.assertNotIn("eng.2", ESPN_TO_XG)
        self.assertNotIn("ned.1", ESPN_TO_XG)


if __name__ == "__main__":
    unittest.main()
