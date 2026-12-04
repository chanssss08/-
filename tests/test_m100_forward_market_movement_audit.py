"""M100 locally observed forward market deltas are diagnostic, not opening odds."""
import copy
import tempfile
import unittest

from scripts.m100_forward_market_ledger import build, canonical, digest
from scripts.m100_forward_market_movement_audit import audit
from test_m100_forward_market_ledger import setup


def _rehash(row):
    row["observation_sha256"] = digest(canonical({
        k: v for k, v in row.items() if k != "observation_sha256"}))


def _future_pair_report():
    with tempfile.TemporaryDirectory() as root:
        setup(root)
        ledger = build(root)
    new = copy.deepcopy(ledger["observations"])
    for row in new:
        row["capture_dir"] = row["capture_dir"] + "-later"
        row["capture_retrieved_at_utc"] = "2026-10-21T11:00:00Z"
        row["receipt_sha256"] = "f" * 64
        row["raw_body_sha256"] = "e" * 64
        if row["market_type"] == "total":
            row["extracted_decimal_prices"]["under"] += 0.05
        if row["market_type"] == "pointSpread":
            row["extracted_side_lines"] = {"home": -0.25, "away": 0.25}
        _rehash(row)
    ledger["observations"] += new
    ledger["observations_total"] = len(ledger["observations"])
    ledger["observations_by_market"] = {
        "moneyline": 2, "pointSpread": 2, "total": 2,
    }
    return ledger


class ForwardLocalMovementTests(unittest.TestCase):
    def test_one_capture_is_not_misrepresented_as_opening_line(self):
        with tempfile.TemporaryDirectory() as root:
            setup(root)
            report = audit(build(root))
        self.assertEqual(report["observations_checked"], 3)
        self.assertEqual(report["groups_with_two_or_more_captures"], 0)
        self.assertEqual(report["groups_with_single_capture"], 3)
        self.assertFalse(report["actual_opening_closing_prices_verified"])
        self.assertFalse(report["bookmaker_quote_clock_authenticated"])
        self.assertFalse(report["production_ready"])

    def test_two_captures_report_only_real_local_delta(self):
        report = audit(_future_pair_report())
        self.assertEqual(report["groups_with_two_or_more_captures"], 3)
        self.assertEqual(report["groups_with_locally_observed_change"], 2)
        self.assertEqual(report["groups_without_locally_observed_change"], 1)
        values = {x["market_type"]: x for x in report["movement_samples"]}
        self.assertFalse(values["moneyline"]["locally_observed_change"])
        self.assertTrue(values["total"]["locally_observed_change"])
        self.assertEqual(values["total"]["price_delta_last_minus_first"]["under"], 0.05)
        self.assertEqual(values["pointSpread"]["line_delta"], -0.5)
        self.assertFalse(values["total"]["official_opening_or_closing_verified"])

    def test_row_hash_mismatch_blocks_tampering(self):
        ledger = _future_pair_report()
        ledger["observations"][0]["extracted_decimal_prices"]["home"] = 999
        with self.assertRaisesRegex(ValueError, "observation_digest"):
            audit(ledger)

    def test_rehashed_forged_price_still_cannot_pass_immutable_capture_reference(self):
        ledger = _future_pair_report()
        ledger["observations"][0]["capture_retrieved_at_utc"] = "2026-10-21T10:10:00Z"
        _rehash(ledger["observations"][0])
        with self.assertRaisesRegex(ValueError, "capture_reference_changed"):
            audit(ledger)

    def test_after_kickoff_even_with_rehashed_row_is_blocked(self):
        ledger = _future_pair_report()
        row = ledger["observations"][0]
        row["capture_retrieved_at_utc"] = "2028-10-21T11:00:00Z"
        _rehash(row)
        with self.assertRaisesRegex(ValueError, "not_captured_before"):
            audit(ledger)

    def test_duplicate_capture_in_same_market_series_is_rejected(self):
        ledger = _future_pair_report()
        repeated = copy.deepcopy(ledger["observations"][0])
        repeated["observation_sha256"] = "0" * 64
        repeated["receipt_sha256"] = "1" * 64
        _rehash(repeated)
        ledger["observations"].append(repeated)
        ledger["observations_total"] += 1
        ledger["observations_by_market"][repeated["market_type"]] += 1
        with self.assertRaises(ValueError):
            audit(ledger)

    def test_promotion_to_verified_market_period_always_blocked(self):
        ledger = _future_pair_report()
        ledger["observations"][0]["period_verified"] = True
        _rehash(ledger["observations"][0])
        with self.assertRaisesRegex(ValueError, "unverified_bookmaker_data_promoted"):
            audit(ledger)

    def test_wrong_fixture_identity_between_snapshots_fails_closed(self):
        ledger = _future_pair_report()
        ledger["observations"][3]["home_team_id"] = "wrong-team"
        _rehash(ledger["observations"][3])
        with self.assertRaisesRegex(ValueError, "fixture_identity_changed"):
            audit(ledger)

    def test_incoherent_totals_line_is_blocked(self):
        ledger = _future_pair_report()
        for row in ledger["observations"]:
            if row["market_type"] == "total":
                row["extracted_side_lines"] = {"over": 2.5, "under": 3.0}
                _rehash(row)
                break
        with self.assertRaisesRegex(ValueError, "totals_line_sides_disagree"):
            audit(ledger)

    def test_data_summary_mismatch_is_rejected(self):
        ledger = _future_pair_report()
        ledger["observations_total"] = 1
        with self.assertRaisesRegex(ValueError, "observation_total_disagrees"):
            audit(ledger)

    def test_replayed_ledger_without_byte_archive_is_never_authenticated(self):
        report = audit(_future_pair_report())
        self.assertFalse(report["original_raw_response_bytes_rechecked"])
        self.assertFalse(report["independent_bookmaker_source_verified"])
        self.assertFalse(report["historical_clv_eligible"])


if __name__ == "__main__":
    unittest.main()
