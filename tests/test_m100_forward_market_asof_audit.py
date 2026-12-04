"""Prospective market evidence must obey the frozen forecast cutoff.

These tests use synthetic, byte-audited ESPN observations. None of the
synthetic quotes or source clocks are independently authenticated.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.m100_forward_market_asof_audit import audit_asof, main
from test_m100_forward_market_movement_audit import _future_pair_report, _rehash

MATCH = "espn:eng.1:10"
KICKOFF = "2026-10-24T14:00:00Z"
FREEZE = "2026-10-21T10:00:00Z"


def frozen_index(when=FREEZE):
    return {
        "status": "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION",
        "source_index_collection_started_utc": "2026-10-20T09:00:00Z",
        "analysis_run_started_at_utc": when,
        "model_commit_sha_declared": "c" * 40,
        "planned_fixtures_observed": 1,
        "frozen_research_forecasts": 1,
        "not_frozen_count": 0,
        "fixtures": [
            {"match_id": MATCH, "espn_kickoff_utc": KICKOFF,
             "status": "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY",
             "research_archive": "m100-" + "a" * 32,
             "manifest_sha256": "b" * 64, "real_forecast_frozen": True,
             "direction": "NO_CALL", "production_ready": False},
        ],
        "auto_scored_matches": 0,
        "predeclared_untouched_cohort": False,
        "m100_release_gate_remains_closed": True,
        "production_ready": False,
    }


class M100ForwardMarketAsOfTests(unittest.TestCase):
    def test_later_prices_never_enter_freeze_asof_quotes(self):
        ledger = _future_pair_report()
        baseline = {q["market_type"]: copy.deepcopy(q["extracted_decimal_prices"])
                    for q in ledger["observations"][:3]}
        result = audit_asof(ledger, frozen_index())
        self.assertEqual(result["frozen_research_fixtures"], 1)
        self.assertEqual(result["asof_local_receipts"], 3)
        self.assertEqual(result["excluded_later_local_receipts"], 3)
        self.assertEqual(result["frozen_fixtures_with_asof_market_evidence"], 1)
        quotes = {q["market_type"]: q
                  for q in result["fixtures"][0]["asof_market_observations"]}
        self.assertEqual(set(quotes), {"moneyline", "total", "pointSpread"})
        for name, quote in quotes.items():
            self.assertEqual(quote["asof_latest_decimal_prices"], baseline[name])
            self.assertFalse(quote["bookmaker_quote_publication_authenticated"])
            self.assertFalse(quote["production_eligible"])
        self.assertFalse(result["historical_bookmaker_timestamps_authenticated"])
        self.assertFalse(result["production_ready"])

    def test_before_any_receipt_is_insufficient_not_synthesized(self):
        result = audit_asof(_future_pair_report(), frozen_index(
            "2026-10-20T10:00:00Z"))
        self.assertEqual(result["asof_local_receipts"], 0)
        self.assertEqual(result["excluded_later_local_receipts"], 6)
        fixture = result["fixtures"][0]
        self.assertEqual(fixture["status"], "NO_MARKET_OBSERVATION_AVAILABLE_AT_FREEZE")
        self.assertEqual(fixture["asof_market_observations"], [])

    def test_later_freeze_has_latest_local_but_no_bookmaker_authentication(self):
        result = audit_asof(_future_pair_report(), frozen_index(
            "2026-10-21T12:00:00Z"))
        self.assertEqual(result["asof_local_receipts"], 6)
        self.assertEqual(result["excluded_later_local_receipts"], 0)
        selections = result["fixtures"][0]["asof_market_observations"]
        self.assertEqual(len(selections), 3)
        self.assertTrue(all(x["local_captures_no_later_than_freeze"] == 2
                            for x in selections))
        self.assertFalse(result["upstream_bookmaker_independence_verified"])

    def test_freeze_at_kickoff_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "strictly_before_kickoff"):
            audit_asof(_future_pair_report(), frozen_index(KICKOFF))

    def test_freeze_before_source_collection_is_rejected(self):
        index = frozen_index()
        index["source_index_collection_started_utc"] = "2026-10-21T11:00:00Z"
        with self.assertRaisesRegex(ValueError, "future_freeze_cutoff"):
            audit_asof(_future_pair_report(), index)

    def test_forged_target_kickoff_blocks_cross_join(self):
        index = frozen_index()
        index["fixtures"][0]["espn_kickoff_utc"] = "2026-10-24T15:00:00Z"
        with self.assertRaisesRegex(ValueError, "kickoff_disagrees"):
            audit_asof(_future_pair_report(), index)

    def test_tampered_future_quote_even_if_excluded_must_fail_ledger_audit(self):
        ledger = _future_pair_report()
        ledger["observations"][-1]["extracted_decimal_prices"]["over"] = 999
        with self.assertRaisesRegex(ValueError, "observation_digest"):
            audit_asof(ledger, frozen_index())

    def test_rehashed_wrong_match_identity_blocks(self):
        ledger = _future_pair_report()
        row = ledger["observations"][-1]
        row["home_team_id"] = "another-team"
        _rehash(row)
        with self.assertRaisesRegex(ValueError, "fixture_identity_changed"):
            audit_asof(ledger, frozen_index())

    def test_forged_production_status_is_rejected(self):
        index = frozen_index()
        index["production_ready"] = True
        with self.assertRaisesRegex(ValueError, "invalid_frozen_research_index"):
            audit_asof(_future_pair_report(), index)

    def test_duplicate_fixture_ids_cannot_change_asof_denominator(self):
        index = frozen_index()
        index["fixtures"].append(copy.deepcopy(index["fixtures"][0]))
        index["frozen_research_forecasts"] = 2
        index["planned_fixtures_observed"] = 2
        with self.assertRaisesRegex(ValueError, "duplicate_frozen_fixture_identity"):
            audit_asof(_future_pair_report(), index)

    def test_failed_cli_never_overwrites_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lp, fp, op = (root / x for x in ("ledger.json", "freeze.json", "out.json"))
            lp.write_text(json.dumps(_future_pair_report()), encoding="utf-8")
            fp.write_text(json.dumps(frozen_index()), encoding="utf-8")
            self.assertEqual(main(["--ledger", str(lp), "--freeze-index",
                                   str(fp), "--output", str(op)]), 0)
            written = op.read_bytes()
            self.assertEqual(main(["--ledger", str(lp), "--freeze-index",
                                   str(fp), "--output", str(op)]), 2)
            self.assertEqual(op.read_bytes(), written)
            report = json.loads(written)
            self.assertEqual(report["asof_local_receipts"], 3)
            self.assertEqual(len(report["ledger_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
