"""Optional ESPN injury evidence: source outage must not cancel a fixture."""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.audit_forward_fixture_source_bytes import audit
from scripts.m100_forward_injury_capture import acquire_injury_sources
from test_fixture_source_bytes import evidence, ARCHIVE

CUTOFF = "2026-10-21T09:30:00Z"
RECEIPT = "2026-10-21T09:31:00Z"
NOW = datetime(2026, 10, 21, 10, 0, tzinfo=timezone.utc)


def prepare(root):
    root = Path(root)
    idx, raw = evidence()
    folder = root / ARCHIVE
    folder.mkdir(parents=True)
    (folder / "receipt.json").write_bytes(base64.b64decode(raw[ARCHIVE]["receipt_base64"]))
    (folder / "response.bin").write_bytes(base64.b64decode(raw[ARCHIVE]["response_base64"]))
    idx.update(source_captures=[{**idx["fixtures"][0]["observations"][0], "league": "eng.1"}],
               raw_captures_saved=1, scheduled_fixtures_observed=1)
    (root / "forward_index.json").write_text(json.dumps(idx))
    report = audit(root, now_utc=NOW)
    assert report["status"] == "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED"
    (root / "fixture_raw_provenance_audit.json").write_text(json.dumps(report))


def fake_capturer(url, capture_root, *, provider_id, upstream_group, timeout, max_bytes):
    ident = url.rsplit("/", 2)[-2]
    path = Path(capture_root) / (provider_id + "-" + ident)
    path.mkdir()
    body = b'{"injuries":[]}'
    receipt = {
        "schema_version":1, "status":"RAW_CAPTURE_ONLY", "request_url":url,
        "response_url":url, "http_status":200, "body_file":"response.bin",
        "body_sha256":hashlib.sha256(body).hexdigest(),
        "retrieved_at_utc":RECEIPT,
    }
    (path/"receipt.json").write_bytes((json.dumps(receipt, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))
    (path/"response.bin").write_bytes(body)
    return path, receipt


class InjuryCaptureResearchTests(unittest.TestCase):
    def test_raw_capture_has_zero_verified_injuries_and_no_lineups(self):
        with tempfile.TemporaryDirectory() as d:
            prepare(d)
            out = acquire_injury_sources(d, capture_root=Path(d)/"injuries",
                                         now_utc=CUTOFF, capture_fn=fake_capturer)
        self.assertEqual(out["requested_teams"], 2)
        self.assertEqual(out["captured_raw_responses"], 2)
        self.assertEqual(out["payload_state_counts"]["DECLARED_EMPTY_INJURIES_UNVERIFIED"], 2)
        self.assertEqual(len(out["teams_requiring_additional_evidence"]), 2)
        self.assertTrue(all(x["absence_of_injuries_established"] is False for x in out["sources"]))
        self.assertEqual(out["status"], "INJURY_SOURCE_RAW_CAPTURED_NOT_VALIDATED")
        self.assertEqual(out["verified_injury_records_for_model"], 0)
        self.assertFalse(out["lineups_requested_or_required"])
        self.assertFalse(out["fixture_forecast_blocked_by_missing_injuries"])
        self.assertFalse(out["production_ready"])
        self.assertTrue(all(x["source_semantics_authenticated"] is False for x in out["sources"]))

    def test_one_injury_provider_error_does_not_block_valid_match(self):
        def outage(url, root, **kwargs):
            if "/teams/2/" in url:
                raise OSError("fixture injury source unavailable")
            return fake_capturer(url, root, **kwargs)
        with tempfile.TemporaryDirectory() as d:
            prepare(d)
            out = acquire_injury_sources(d, capture_root=Path(d)/"injuries",
                                         now_utc=CUTOFF, capture_fn=outage)
        self.assertEqual(out["captured_raw_responses"], 1)
        self.assertEqual(len(out["capture_errors"]), 1)
        self.assertEqual(out["verified_injury_records_for_model"], 0)
        self.assertFalse(out["fixture_forecast_blocked_by_missing_injuries"])

    def test_all_sources_unavailable_are_not_reported_as_no_injuries(self):
        def outage(*a, **k):
            raise OSError("rate limited")
        with tempfile.TemporaryDirectory() as d:
            prepare(d)
            out = acquire_injury_sources(d, capture_root=Path(d)/"injuries",
                                         now_utc=CUTOFF, capture_fn=outage)
        self.assertEqual(out["status"], "NO_VERIFIED_INJURY_SOURCE_CAPTURE")
        self.assertEqual(out["captured_raw_responses"], 0)
        self.assertEqual(len(out["capture_errors"]), 2)
        self.assertFalse(out["fixture_forecast_blocked_by_missing_injuries"])

    def test_capture_refuses_unchecked_fixture_index(self):
        with tempfile.TemporaryDirectory() as d:
            prepare(d)
            (Path(d)/"fixture_raw_provenance_audit.json").unlink()
            with self.assertRaises(OSError):
                acquire_injury_sources(d, capture_root=Path(d)/"injuries",
                                       now_utc=CUTOFF, capture_fn=fake_capturer)

    def test_past_fixture_does_not_trigger_injury_capture(self):
        with tempfile.TemporaryDirectory() as d:
            prepare(d)
            out = acquire_injury_sources(d, capture_root=Path(d)/"injuries",
                                         now_utc="2026-10-25T10:00:00Z",
                                         capture_fn=fake_capturer)
        self.assertEqual(out["requested_teams"], 0)
        self.assertEqual(out["captured_raw_responses"], 0)

    def test_source_response_not_json_never_verified(self):
        def invalid(url, capture_root, **kw):
            path, receipt = fake_capturer(url, capture_root, **kw)
            (path/"response.bin").write_bytes(b"not-json")
            return path, receipt
        with tempfile.TemporaryDirectory() as d:
            prepare(d)
            out = acquire_injury_sources(d, capture_root=Path(d)/"injuries",
                                         now_utc=CUTOFF, capture_fn=invalid)
        self.assertEqual(out["captured_raw_responses"], 0)
        self.assertEqual(len(out["capture_errors"]), 2)


class InjuryWorkflowContractTests(unittest.TestCase):
    def test_injury_failure_never_cancels_main_fixture_ingestion(self):
        flow = (Path(__file__).resolve().parents[1]/".github/workflows/m100-forward-fixtures.yml").read_text()
        self.assertIn("id: injury_capture\n        continue-on-error: true", flow)
        self.assertIn("python scripts/m100_forward_injury_capture.py", flow)
        publisher = flow.split("      - name: Publish latest source observation index to main",1)[1]
        self.assertIn("steps.raw_audit.outcome == 'success'", publisher)
        self.assertIn("steps.market_ledger.outcome == 'success'", publisher)
        self.assertNotIn("steps.injury_capture.outcome == 'success'", publisher)


if __name__ == "__main__":
    unittest.main()

