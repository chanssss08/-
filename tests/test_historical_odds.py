import unittest
import io
import json
import tempfile
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import import_historical_odds as importer

from scripts.import_historical_odds import first_complete_handicap, first_complete_odds, parse_csv_bytes, parse_date, parse_handicap_line, parse_number


class HistoricalOddsImportTests(unittest.TestCase):
    def test_parse_date_supports_common_source_formats(self):
        self.assertEqual(parse_date("10/08/2018"), "2018-08-10")
        self.assertEqual(parse_date("10/08/18"), "2018-08-10")
        self.assertEqual(parse_date("2018-08-10"), "2018-08-10")
        self.assertIsNone(parse_date("not-a-date"))

    def test_odds_must_be_complete_finite_and_above_one(self):
        self.assertEqual(first_complete_odds({"AvgH": "2.0", "AvgD": "3.2", "AvgA": "4.1"}, "Avg"),
                         {"home": 2.0, "draw": 3.2, "away": 4.1, "source": "Avg"})
        self.assertIsNone(first_complete_odds({"AvgH": "2.0", "AvgD": "", "AvgA": "4.1"}, "Avg"))
        self.assertIsNone(parse_number("nan"))
        self.assertIsNone(parse_number("1.0"))

    def test_handicap_line_and_odds_require_complete_valid_source_values(self):
        row = {"AHh": "-0.75", "AvgAHH": "1.91", "AvgAHA": "1.99"}
        self.assertEqual(first_complete_handicap(row), {
            "line_home": -0.75, "home": 1.91, "away": 1.99, "source": "AvgAH"
        })
        self.assertIsNone(first_complete_handicap({"AHh": "-0.5", "AvgAHH": "1.91", "AvgAHA": ""}))
        self.assertEqual(parse_handicap_line("0"), 0.0)
        self.assertIsNone(parse_handicap_line("nan"))
        self.assertIsNone(parse_handicap_line("99"))

    def test_parse_csv_imports_asian_handicap_odds(self):
        raw = (
            "Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR,AvgH,AvgD,AvgA,AHh,AvgAHH,AvgAHA\n"
            "10/08/2018,Arsenal,Leicester,4,3,H,1.50,4.20,6.50,-1.0,1.95,1.90\n"
        ).encode("utf-8")
        rows = parse_csv_bytes(raw, "2018-19", "england_premier_league", "E0", "https://example.test/E0.csv")
        self.assertEqual(rows[0]["odds_asian_handicap"], {
            "line_home": -1.0, "home": 1.95, "away": 1.9, "source": "AvgAH"
        })

    def test_parse_csv_imports_average_odds_and_scores(self):
        raw = (
            "Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR,AvgH,AvgD,AvgA,Avg>2.5,Avg<2.5\n"
            "10/08/2018,Arsenal,Leicester,4,3,H,1.50,4.20,6.50,1.80,2.00\n"
        ).encode("utf-8")
        rows = parse_csv_bytes(raw, "2018-19", "england_premier_league", "E0", "https://example.test/E0.csv")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2018-08-10")
        self.assertEqual(rows[0]["result"], "H")
        self.assertEqual(rows[0]["odds_1x2"]["source"], "Avg")
        self.assertEqual(rows[0]["odds_over_under_2_5"]["over_2_5"], 1.8)

    def test_parse_csv_falls_back_to_b365_when_average_odds_missing(self):
        raw = (
            "Date,HomeTeam,AwayTeam,B365H,B365D,B365A\n"
            "10/08/2018,Arsenal,Leicester,1.50,4.20,6.50\n"
        ).encode("utf-8")
        rows = parse_csv_bytes(raw, "2018-19", "england_premier_league", "E0", "https://example.test/E0.csv")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["odds_1x2"]["source"], "B365")
        self.assertIsNone(rows[0]["result"])


class TotalsSourceIntegrityTests(unittest.TestCase):
    def parse_totals(self, avg_over, avg_under, b365_over, b365_under):
        raw = (
            "Date,HomeTeam,AwayTeam,AvgH,AvgD,AvgA,Avg>2.5,Avg<2.5,B365>2.5,B365<2.5\n"
            f"10/08/2018,Home,Away,2.1,3.2,3.6,{avg_over},{avg_under},{b365_over},{b365_under}\n"
        ).encode("utf-8")
        rows = parse_csv_bytes(raw, "2018-19", "test", "T0", "https://example.test/T0.csv")
        self.assertEqual(len(rows), 1)
        return rows[0]["odds_over_under_2_5"]

    def test_complete_average_pair_has_priority(self):
        self.assertEqual(self.parse_totals("1.8", "2.0", "1.9", "1.95"),
                         {"over_2_5": 1.8, "under_2_5": 2.0, "source": "Avg"})

    def test_partial_average_falls_back_to_entire_b365_pair(self):
        for over, under in (("1.8", ""), ("", "2.0")):
            with self.subTest(over=over, under=under):
                self.assertEqual(self.parse_totals(over, under, "1.9", "1.95"),
                                 {"over_2_5": 1.9, "under_2_5": 1.95, "source": "B365"})

    def test_complementary_partial_sources_do_not_form_quote(self):
        for values in (("1.8", "", "", "1.95"), ("", "2.0", "1.9", "")):
            with self.subTest(values=values):
                self.assertIsNone(self.parse_totals(*values))

    def test_invalid_average_leg_uses_complete_fallback(self):
        for invalid in ("nan", "inf", "1.0", "bad"):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.parse_totals("1.8", invalid, "1.9", "1.95"),
                                 {"over_2_5": 1.9, "under_2_5": 1.95, "source": "B365"})

    def test_missing_totals_preserves_fixture_with_null_market(self):
        self.assertIsNone(self.parse_totals("", "", "", ""))


class ImportPublicationTests(unittest.TestCase):
    RAW = b"Date,HomeTeam,AwayTeam,AvgH,AvgD,AvgA\n10/08/2018,Home,Away,2.1,3.2,3.6\n"

    def run_import(self, responses, fails=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            odds, manifest = root / "odds.jsonl", root / "manifest.json"
            odds.write_bytes(b"previous archive\n")
            manifest.write_bytes(b"previous manifest\n")
            with patch.multiple(importer, OUT_DIR=root, OUT=odds, MANIFEST=manifest,
                                SEASONS={"2018-19": "1819"}, LEAGUES={"one": "T0", "two": "T1"}), \
                 patch.object(importer, "fetch", side_effect=responses), \
                 patch.object(importer.time, "sleep"), redirect_stdout(io.StringIO()):
                if fails:
                    with self.assertRaises(SystemExit):
                        importer.main()
                    self.assertEqual(odds.read_bytes(), b"previous archive\n")
                    self.assertEqual(manifest.read_bytes(), b"previous manifest\n")
                else:
                    self.assertEqual(importer.main(), 0)
                    result = json.loads(manifest.read_text(encoding="utf-8"))
                    self.assertEqual(result["status"], "IMPORTED")
                    self.assertEqual(result["records_imported"], 2)
                    self.assertEqual(len(result["sources_imported"]), 2)
                    self.assertEqual(len(odds.read_text(encoding="utf-8").splitlines()), 2)

    def test_failed_source_preserves_existing_archive_and_manifest(self):
        self.run_import([self.RAW, TimeoutError("source timed out")], fails=True)

    def test_empty_source_preserves_existing_archive_and_manifest(self):
        self.run_import([self.RAW, b"Date,HomeTeam,AwayTeam\n"], fails=True)

    def test_duplicate_odds_ids_refuse_publication(self):
        duplicated = self.RAW + self.RAW.splitlines(keepends=True)[1]
        self.run_import([duplicated, self.RAW], fails=True)

    def test_complete_source_matrix_is_published(self):
        self.run_import([self.RAW, self.RAW])

    def test_transient_fetch_failure_is_retried(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = self.RAW
        with patch.object(importer.urllib.request, "urlopen", side_effect=[TimeoutError(), response]) as open_url, \
             patch.object(importer.time, "sleep"):
            self.assertEqual(importer.fetch("https://example.test/data.csv"), self.RAW)
            self.assertEqual(open_url.call_count, 2)

    def test_exhausted_fetch_retries_propagate_failure(self):
        with patch.object(importer.urllib.request, "urlopen", side_effect=TimeoutError()) as open_url, \
             patch.object(importer.time, "sleep"):
            with self.assertRaises(TimeoutError):
                importer.fetch("https://example.test/data.csv")
            self.assertEqual(open_url.call_count, 3)

    def test_missing_source_http_404_is_not_retried(self):
        error = urllib.error.HTTPError("https://example.test/missing", 404, "missing", {}, None)
        with patch.object(importer.urllib.request, "urlopen", side_effect=error) as open_url, \
             patch.object(importer.time, "sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                importer.fetch("https://example.test/missing")
            self.assertEqual(open_url.call_count, 1)


if __name__ == "__main__":
    unittest.main()


