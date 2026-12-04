import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.extract_understat_history import extract_capture


class UnderstatHistoryExtractionTests(unittest.TestCase):
    def test_ligue_1_acquisition_and_extraction(self):
        from scripts.capture_understat_history import acquire
        with patch('scripts.capture_understat_history.capture', return_value=('path', {})) as mocked:
            acquire('Ligue_1', 2025, Path('unused'))
            self.assertEqual(mocked.call_args.args[0], 'https://understat.com/getLeagueData/Ligue_1/2025')
        with tempfile.TemporaryDirectory() as root:
            self.write_capture(root)
            path=Path(root, 'receipt.json')
            receipt=json.loads(path.read_bytes())
            for key in ('request_url','response_url'):
                receipt[key]=receipt[key].replace('/EPL/', '/Ligue_1/')
            path.write_text(json.dumps(receipt))
            result=extract_capture(root,league_code='Ligue_1',season=2025,competition='france_ligue_1')
            self.assertEqual(result['rows'][0]['competition'],'france_ligue_1')

    def test_league_identifier_cannot_escape_url_path(self):
        from scripts.capture_understat_history import acquire
        for league in ('../EPL','EPL/2025','Ligue_1?x=1','1league',''):
            with self.subTest(league=league), self.assertRaises(ValueError):
                acquire(league,2025,Path('unused'))

    def write_capture(self, root, *, compressed=False, mutate=None):
        row = {"id": "1", "isResult": True, "datetime": "2025-08-15 19:00:00",
               "h": {"title": "Home"}, "a": {"title": "Away"}, "xG": {"h": "1.2", "a": "0.8"}}
        data = {"dates": [row]}
        if mutate:
            mutate(data)
        body = json.dumps(data).encode()
        body = gzip.compress(body) if compressed else body
        receipt = {"schema_version": 1, "status": "RAW_CAPTURE_ONLY", "http_status": 200,
                   "body_file": "response.bin", "body_bytes": len(body), "body_sha256": hashlib.sha256(body).hexdigest(),
                   "retrieved_at_utc": "2026-10-21T10:00:00Z", "response_headers": {"Content-Encoding": "gzip" if compressed else "identity"},
                   "request_url": "https://understat.com/getLeagueData/EPL/2025",
                   "response_url": "https://understat.com/getLeagueData/EPL/2025"}
        Path(root, "response.bin").write_bytes(body)
        Path(root, "receipt.json").write_text(json.dumps(receipt))

    def extract(self, root):
        return extract_capture(root, league_code="EPL", season=2025, competition="League")

    def test_plain_and_gzip_keep_current_availability_not_match_time(self):
        for compressed in (False, True):
            with self.subTest(compressed=compressed), tempfile.TemporaryDirectory() as root:
                self.write_capture(root, compressed=compressed)
                result = self.extract(root)
                row = result["rows"][0]
                self.assertEqual(row["available_at_utc"], "2026-10-21T10:00:00Z")
                self.assertEqual(row["date"], "2025-08-15")
                self.assertEqual(row["home_xg"], 1.2)
                self.assertEqual(row["source_pointer"], "/dates/0")
                self.assertFalse(result["historical_availability_verified"])

    def test_goals_remain_separate_from_predictive_rows(self):
        with tempfile.TemporaryDirectory() as root:
            self.write_capture(root, mutate=lambda d: d["dates"][0].update(goals={"h": "2", "a": "1"}))
            result = self.extract(root)
            self.assertEqual(result["outcomes"][0]["home_goals"], 2)
            self.assertNotIn("home_goals", result["rows"][0])
            self.assertEqual(result["rows"][0]["available_at_utc"], "2026-10-21T10:00:00Z")

    def test_unfinished_fixture_is_not_training_history(self):
        with tempfile.TemporaryDirectory() as root:
            self.write_capture(root, mutate=lambda d: d["dates"][0].update(isResult=False))
            self.assertEqual(self.extract(root)["rows"], [])

    def test_duplicate_and_malformed_xg_block(self):
        for change in (lambda d: d["dates"].append(d["dates"][0]),
                       lambda d: d["dates"][0]["xG"].update(h="NaN")):
            with tempfile.TemporaryDirectory() as root:
                self.write_capture(root, mutate=change)
                with self.assertRaises(ValueError):
                    self.extract(root)

    def test_tampered_response_and_wrong_season_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            self.write_capture(root)
            with self.assertRaises(ValueError):
                extract_capture(root, league_code="EPL", season=2024, competition="League")
            Path(root, "response.bin").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                self.extract(root)
