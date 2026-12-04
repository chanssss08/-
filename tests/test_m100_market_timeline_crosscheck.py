"""Research comparison must reconcile with supplied raw-byte market timelines.

Raw bytes and provider clocks remain unauthenticated. Conflicts suppress only
market comparisons, never the independent historical xG forecast.
"""
import base64
import copy
import hashlib
import json
import unittest

from m100_engine import analyze
from test_m100_engine import envelope


def _capture(row, name, stamp, retrieved, price_change=None):
    source = {**row, "upstream_group": name + "-independent-declared"}
    source["observed_at_utc"] = stamp
    source["retrieved_at_utc"] = retrieved
    if row["market"] in ("asian_handicap", "totals"):
        source["line_role"] = "main"
    if price_change:
        source.update(price_change)
    raw = json.dumps(source, sort_keys=True, separators=(",", ":")).encode()
    quote = {**source, "capture_id": name + "-" + stamp,
             "source_body_sha256": hashlib.sha256(raw).hexdigest()}
    return quote, base64.b64encode(raw).decode()


def timeline(data, market="1x2", *, change_latest=None):
    quotes, bodies = [], {}
    for original in data["market_quotes"][market]:
        name = original["bookmaker_id"]
        early = _capture(original, name, "2026-10-21T09:45:00Z",
                         "2026-10-21T09:46:00Z")
        latest = _capture(original, name, original["observed_at_utc"],
                          original["retrieved_at_utc"],
                          change_latest if name == "a" else None)
        for quote, raw in (early, latest):
            quotes.append(quote)
            bodies[quote["capture_id"]] = raw
    return {market: {"quotes": quotes, "raw_bodies": bodies}}


class M100MarketTimelineCrosscheckTests(unittest.TestCase):
    def test_matching_byte_bound_1x2_keeps_research_comparison(self):
        data = envelope()
        data["market_timeline"] = timeline(data)
        result = analyze(data)
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertIsNotNone(result["market_comparison"]["1x2"])
        self.assertTrue(result["market_timeline_crosscheck"]["markets"]["1x2"]["matched"])
        self.assertFalse(result["market_timeline_crosscheck"]["external_provenance_authenticated"])
        self.assertFalse(result["production_ready"])

    def test_divergent_raw_price_blocks_comparison_not_forecast(self):
        data = envelope()
        baseline = analyze(data)["research_forecast"]
        data["market_timeline"] = timeline(data, change_latest={"home": 2.2})
        result = analyze(data)
        self.assertEqual(result["research_forecast"], baseline)
        self.assertIsNone(result["market_comparison"]["1x2"])
        self.assertEqual(result["market_timeline_crosscheck"]["markets"]["1x2"]["reason"],
                         "latest_snapshot_disagrees_with_raw_bytes")
        self.assertEqual(len(result["market_comparison"]["totals"]), 2)

    def test_bad_raw_archive_blocks_only_supplied_market(self):
        data = envelope()
        payload = timeline(data)
        one_id = next(iter(payload["1x2"]["raw_bodies"]))
        payload["1x2"]["raw_bodies"][one_id] = "!!!!"
        data["market_timeline"] = payload
        result = analyze(data)
        self.assertIsNone(result["market_comparison"]["1x2"])
        self.assertEqual(result["market_timeline_crosscheck"]["markets"]["1x2"]["reason"],
                         "timeline_archive_not_eligible")
        self.assertEqual(len(result["market_comparison"]["asian_handicap"]), 2)

    def test_matching_totals_main_line_preserves_settlement_comparison(self):
        data = envelope()
        data["market_timeline"] = timeline(data, market="totals")
        result = analyze(data)
        self.assertTrue(result["market_timeline_crosscheck"]["markets"]["totals"]["matched"])
        self.assertEqual(len(result["market_comparison"]["totals"]), 2)
        self.assertIsNotNone(result["market_comparison"]["1x2"])

    def test_invalid_timeline_payload_cannot_bypass_crosscheck(self):
        data = envelope()
        original = analyze(copy.deepcopy(data))["research_forecast"]
        data["market_timeline"] = {"unexpected_market": {}}
        result = analyze(data)
        self.assertEqual(result["research_forecast"], original)
        self.assertIsNone(result["market_comparison"]["1x2"])
        self.assertEqual(result["market_comparison"]["asian_handicap"], [])
        self.assertEqual(result["market_comparison"]["totals"], [])
        self.assertEqual(result["market_timeline_crosscheck"]["status"],
                         "BLOCKED_INVALID_TIMELINE_INPUT")


if __name__ == "__main__":
    unittest.main()
