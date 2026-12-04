"""Tests for end-to-end original-byte market observation accumulation."""
import base64
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.audit_forward_fixture_source_bytes import audit
from scripts.m100_forward_market_ledger import build, main
from test_fixture_source_bytes import evidence, ARCHIVE


NOW = datetime(2026, 10, 21, 10, 0, tzinfo=timezone.utc)


def setup(root):
    root = Path(root)
    index, bundles = evidence()
    bundle = bundles[ARCHIVE]
    p = root / ARCHIVE
    p.mkdir(parents=True, exist_ok=True)
    (p / "response.bin").write_bytes(base64.b64decode(bundle["response_base64"]))
    (p / "receipt.json").write_bytes(base64.b64decode(bundle["receipt_base64"]))
    index.update(
        source_captures=[{**index["fixtures"][0]["observations"][0], "league": "eng.1"}],
        raw_captures_saved=1, scheduled_fixtures_observed=1)
    (root / "forward_index.json").write_text(json.dumps(index))
    result = audit(root, now_utc=NOW)
    if result["status"] != "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED":
        raise ValueError(str(result))
    (root / "fixture_raw_provenance_audit.json").write_text(json.dumps(result))
    return index


class RealMarketLedgerTests(unittest.TestCase):
    def test_original_espn_quotes_are_preserved_but_unverified(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            report = build(d)
        self.assertEqual(report["observations_added_this_capture"], 3)
        self.assertEqual(report["fixtures_with_observations"], 1)
        self.assertEqual(report["observations_by_market"], {
            "moneyline": 1, "pointSpread": 1, "total": 1})
        for row in report["observations"]:
            self.assertEqual(row["capture_dir"], ARCHIVE)
            self.assertEqual(row["original_json_field_label"], "close")
            self.assertIsNone(row["publisher_observed_at_utc"])
            self.assertFalse(row["opening_or_closing_verified"])
            self.assertFalse(row["period_verified"])
            self.assertFalse(row["production_eligible"])
        self.assertFalse(report["true_opening_latest_quote_verified"])
        self.assertFalse(report["independent_bookmaker_consensus_verified"])
        self.assertFalse(report["historical_clv_eligible"])
        self.assertFalse(report["production_ready"])

    def test_cumulative_ledger_replaying_same_capture_deduplicates(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            existing = build(d)
            saved = Path(d) / "previous.json"
            saved.write_text(json.dumps(existing))
            next_report = build(d, previous_path=saved)
            self.assertEqual(next_report["observations_added_this_capture"], 0)
            self.assertEqual(next_report["observations_total"], 3)

    def test_tampered_previous_prices_refused_even_with_same_hash(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            earlier = build(d)
            earlier["observations"][0]["extracted_decimal_prices"]["home"] = 999
            previous = Path(d) / "previous.json"
            previous.write_text(json.dumps(earlier))
            with self.assertRaisesRegex(ValueError, "modified_prior"):
                build(d, previous_path=previous)

    def test_cannot_promote_previous_ledger_to_verified_period(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            earlier = build(d)
            earlier["observations"][0]["period_verified"] = True
            previous = Path(d) / "previous.json"
            previous.write_text(json.dumps(earlier))
            with self.assertRaises(ValueError):
                build(d, previous_path=previous)

    def test_bad_or_missing_raw_audit_blocks_archive(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            (Path(d)/"fixture_raw_provenance_audit.json").unlink()
            with self.assertRaises(OSError):
                build(d)

    def test_modified_index_needs_new_bytes_audit(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            path = Path(d)/"forward_index.json"
            obj = json.loads(path.read_text())
            obj["fixtures"][0]["home_team"]["name"] = "Fake"
            path.write_text(json.dumps(obj))
            with self.assertRaisesRegex(ValueError, "not_original_byte_audited"):
                build(d)

    def test_direct_capture_mutation_rejected_not_synthesized(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            (Path(d)/ARCHIVE/"response.bin").write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                build(d)

    def test_empty_previous_is_new_collection(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            self.assertEqual(build(d, previous_path=Path(d)/"no-file.json")[
                "observations_added_this_capture"], 3)

    def test_safe_cli_creates_research_output_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            out = Path(d)/"ledger.json"
            args = ["--root", d, "--output", str(out)]
            self.assertEqual(main(args), 0)
            self.assertEqual(main(args), 2)
            self.assertEqual(json.loads(out.read_text())["observations_total"], 3)


class MarketCaptureWorkflowContractTests(unittest.TestCase):
    def test_deploy_requires_real_byte_audit_and_market_ledger(self):
        flow = (Path(__file__).resolve().parents[1] / ".github/workflows/m100-forward-fixtures.yml").read_text()
        self.assertIn("id: market_ledger", flow)
        self.assertIn("python scripts/m100_forward_market_ledger.py", flow)
        self.assertIn("id: market_movement", flow)
        self.assertIn("python scripts/m100_forward_market_movement_audit.py", flow)
        self.assertIn("steps.market_movement.outcome == 'success'", flow)
        self.assertIn("data/matches/m100_forward_market_movement_audit.json", flow)
        self.assertIn("steps.raw_audit.outcome == 'success' && steps.market_ledger.outcome == 'success'", flow)
        self.assertIn("data/matches/m100_forward_market_observation_ledger.json", flow)
        self.assertIn("gh workflow run m100-forward-xg-freeze.yml", flow)


if __name__ == "__main__":
    unittest.main()
