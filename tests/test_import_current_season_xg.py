"""No-network importer integration: preserve the historical archive on every refresh."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import import_understat_xg as importer


def historical_archive(root):
    rows = []
    sources = []
    for year in range(2018, 2026):
        for i, (code, league) in enumerate(importer.LEAGUES.items()):
            rows.append({"league": league, "season_start_year": year,
                         "source_match_id": str(1000 + year*10 + i),
                         "date": f"{year}-10-01", "home_team": "Home " + code,
                         "away_team": "Away " + code,
                         "home_xg": 1.1, "away_xg": .8,
                         "fetched_at_utc": "2026-10-17T00:00:00Z",
                         "source": "Understat", "source_url": "https://understat.com/"})
            sources.append({"league": league, "season_start_year": year,
                            "league_code": code, "records_imported": 1,
                            "url": f"https://understat.com/getLeagueData/{code}/{year}",
                            "sha256": "b" * 64, "source_bytes": 300,
                            "status": "imported"})
    p = Path(root)
    (p / "understat_xg_2018_2026.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (p / "understat_xg_manifest.json").write_text(
        json.dumps({"dataset": "understat_xg_2018_2026.jsonl",
                    "records_imported": len(rows), "sources": sources,
                    "skipped_count": 0}), encoding="utf-8")
    return rows


def reply(url):
    league = url.rsplit("/", 2)[-2]
    code = list(importer.LEAGUES).index(league)
    return json.dumps({"dates": [{
        "id": str(9900 + code), "isResult": True,
        "datetime": "2026-10-01 12:00:00",
        "h": {"title": "H-" + league}, "a": {"title": "A-" + league},
        "goals": {"h": "2", "a": "1"},
        "xG": {"h": "1.2", "a": "0.7"}}]}).encode("utf-8")


class ImportCurrentSeasonTests(unittest.TestCase):
    def check(self, fail_league=None, extra_current=0):
        with tempfile.TemporaryDirectory() as tmp:
            historic = historical_archive(tmp)
            archive_path = Path(tmp, "understat_xg_2018_2026.jsonl")
            manifest_path = Path(tmp, "understat_xg_manifest.json")
            if extra_current:
                added = [{**historic[0], "season_start_year": 2026,
                          "source_match_id": str(8800 + i)}
                         for i in range(extra_current)]
                with archive_path.open("a", encoding="utf-8") as out:
                    out.writelines(json.dumps(r) + "\n" for r in added)
                old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                old_manifest["records_imported"] += len(added)
                manifest_path.write_text(json.dumps(old_manifest), encoding="utf-8")
            before = archive_path.read_bytes()
            calls = []
            def fake_fetch(url):
                calls.append(url)
                if fail_league and "/" + fail_league + "/" in url:
                    raise ValueError("provider unavailable")
                return reply(url)
            with (patch.object(importer, "OUT", Path(tmp)),
                  patch.object(importer, "DEST", archive_path),
                  patch.object(importer, "MANIFEST", manifest_path),
                  patch.object(importer, "fetch_json", side_effect=fake_fetch),
                  patch.object(importer.time, "sleep", return_value=None)):
                if fail_league or extra_current > 5:
                    with self.assertRaises(SystemExit):
                        importer.main()
                    self.assertEqual(archive_path.read_bytes(), before)
                    self.assertFalse(Path(tmp, "current_season_xg_audit.json").exists())
                else:
                    importer.main()
                    parsed = [json.loads(x) for x in archive_path.read_text().splitlines()]
                    self.assertEqual(parsed[:40], sorted(historic,
                        key=lambda r: (r["date"], r["league"], r["home_team"], r["away_team"])))
                    self.assertEqual(len(parsed), 45)
                    current = json.loads(Path(tmp, "current_season_xg_audit.json").read_text())
                    self.assertTrue(current["eligible"])
                    self.assertFalse(current["historical_prematch_availability_verified"])
                    manifest = json.loads(manifest_path.read_text())
                    self.assertTrue(manifest["historical_records_reused_without_rewriting"])
                    self.assertIn(2026, manifest["seasons_present"])
            self.assertEqual(len(calls), 5)
            self.assertTrue(all(url.endswith("/2026") for url in calls))

    def test_reuse_old_history_and_fetch_only_current_season(self):
        self.check()

    def test_missing_league_keeps_previous_archive_unmodified(self):
        self.check(fail_league="Ligue_1")

    def test_live_source_regression_does_not_replace_existing_archive(self):
        self.check(extra_current=6)


if __name__ == "__main__":
    unittest.main()
