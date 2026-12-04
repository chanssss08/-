import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.extract_understat_history import extract_capture
from scripts.verify_understat_capture_bundle import verify_capture_bundle


class UnderstatRawFixtureProofTests(unittest.TestCase):
    def prepare(self, root, *, compressed=False, wrong_header=False):
        body = json.dumps({"dates": [
            {"id": "12345", "isResult": True, "datetime": "2026-10-19 20:00:00",
             "h": {"title": "Home FC"}, "a": {"title": "Away FC"},
             "xG": {"h": "1.3", "a": "0.7"}, "goals": {"h": "1", "a": "0"}},
            {"id": "12346", "isResult": False, "datetime": "2026-11-19 20:00:00",
             "h": {"title": "Future FC"}, "a": {"title": "Visitors"},
             "xG": {"h": "0", "a": "0"}}
        ]}).encode()
        raw = gzip.compress(body) if compressed else body
        receipt = {"schema_version": 1, "status": "RAW_CAPTURE_ONLY",
                   "http_status": 200, "body_file": "response.bin",
                   "body_bytes": len(raw), "body_sha256": hashlib.sha256(raw).hexdigest(),
                   "retrieved_at_utc": "2026-10-23T08:00:00Z",
                   "response_headers": {"Content-Encoding":
                       "identity" if wrong_header else "gzip" if compressed else "identity"},
                   "request_url": "https://understat.com/getLeagueData/EPL/2026",
                   "response_url": "https://understat.com/getLeagueData/EPL/2026"}
        Path(root, "response.bin").write_bytes(raw)
        Path(root, "receipt.json").write_text(json.dumps(receipt))
        return extract_capture(root, league_code="EPL", season=2026,
                               competition="england_premier_league")

    def test_exact_raw_bytes_bind_to_completed_fixture_measurements(self):
        with tempfile.TemporaryDirectory() as d:
            extracted = self.prepare(d)
            a = verify_capture_bundle(d, extracted)
            self.assertEqual(a["archive_match_count"], 1)
            self.assertEqual(a["completed_source_match_count"], 1)
            self.assertFalse(a["production_ready"])
            self.assertFalse(a["historical_prematch_availability_verified"])
            self.assertEqual(a["artifact_retention_days"], 90)

    def test_headerless_gzip_magic_still_keeps_original_raw_digest(self):
        with tempfile.TemporaryDirectory() as d:
            extracted = self.prepare(d, compressed=True, wrong_header=True)
            a = verify_capture_bundle(d, extracted)
            self.assertEqual(extracted["source_body_sha256"], a["source_body_sha256"])

    def test_claimed_http_gzip_keeps_original_raw_digest(self):
        with tempfile.TemporaryDirectory() as d:
            extracted = self.prepare(d, compressed=True)
            a = verify_capture_bundle(d, extracted)
            self.assertEqual(a["archive_match_count"], 1)

    def test_tampered_payload_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            extracted = self.prepare(d)
            Path(d, "response.bin").write_bytes(b'{"dates":[]}')
            with self.assertRaises(ValueError):
                verify_capture_bundle(d, extracted)

    def test_modified_extracted_xg_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            extracted = self.prepare(d)
            extracted["rows"][0]["home_xg"] = 9.5
            with self.assertRaises(ValueError):
                verify_capture_bundle(d, extracted)

    def test_modified_extracted_fixture_id_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            extracted = self.prepare(d)
            extracted["rows"][0]["match_id"] = "understat:999"
            with self.assertRaises(ValueError):
                verify_capture_bundle(d, extracted)

    def test_result_rows_may_not_be_silently_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            extracted = self.prepare(d)
            extracted["rows"].clear()
            with self.assertRaises(ValueError):
                verify_capture_bundle(d, extracted)

    def test_capture_retrieval_clock_may_not_be_backdated_in_extraction(self):
        with tempfile.TemporaryDirectory() as d:
            extracted = self.prepare(d)
            extracted["rows"][0]["available_at_utc"] = "2026-10-19T20:00:00Z"
            with self.assertRaises(ValueError):
                verify_capture_bundle(d, extracted)


if __name__ == "__main__":
    unittest.main()
