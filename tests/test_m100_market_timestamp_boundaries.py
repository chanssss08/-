"""M100 market quote timestamp boundary regressions.

The audit validates declared quote times against the analysis cutoff. It does
not independently authenticate the bookmaker identity or prove the source's
historical publication time.
"""
import unittest
from market_validation.market_audit import audit_1x2_quotes
from market_validation.line_market_audit import audit_line_quotes


def q(name, **changes):
    return {
        "match_id": "fixture-1", "bookmaker_id": name,
        "observed_at_utc": "2026-10-24T10:55:00Z",
        "retrieved_at_utc": "2026-10-24T10:56:00Z",
        "source_url": "https://example.org/odds",
        "home": 2.1, "draw": 3.3, "away": 3.7,
        **changes,
    }


def run(rows):
    return audit_1x2_quotes(
        rows, match_id="fixture-1", kickoff_utc="2026-10-24T12:00:00Z",
        analysis_at_utc="2026-10-24T11:00:00Z",
        allowed_bookmakers=["a", "b"], max_age_seconds=600,
    )


def line_q(name, **changes):
    row = q(name)
    for key in ("home", "draw", "away"):
        row.pop(key)
    row.update(market="totals", period="full_time", odds_format="decimal",
               line=2.5, over_odds=1.9, under_odds=1.95)
    row.update(changes)
    return row


class MarketTimestampBoundaryTests(unittest.TestCase):
    def test_quote_observed_after_cutoff_is_rejected_even_if_retrieved_before(self):
        result = run([q("a", observed_at_utc="2026-10-24T11:00:01Z"), q("b")])
        self.assertFalse(result["eligible"])
        self.assertIn("quote_after_cutoff", result["rejected_quotes"][0]["reasons"])

    def test_quote_retrieved_after_cutoff_is_rejected_even_if_observed_before(self):
        result = run([q("a", retrieved_at_utc="2026-10-24T11:00:01Z"), q("b")])
        self.assertFalse(result["eligible"])
        self.assertIn("quote_after_cutoff", result["rejected_quotes"][0]["reasons"])

    def test_naive_timestamps_fail_closed(self):
        result = run([q("a", observed_at_utc="2026-10-24T10:55:00"), q("b")])
        self.assertFalse(result["eligible"])
        self.assertIn("invalid_quote_timestamp", result["rejected_quotes"][0]["reasons"])

    def test_market_audit_explicitly_does_not_authenticate_source(self):
        result = run([q("a"), q("b")])
        self.assertTrue(result["eligible"])
        self.assertFalse(result["production_ready"])
        self.assertEqual(result["module_version"], "M99.7.8-market-gate")

    def test_totals_quotes_after_cutoff_are_rejected(self):
        rows = [
            line_q("a", observed_at_utc="2026-10-24T11:00:01Z"),
            line_q("b"),
        ]
        result = audit_line_quotes(
            rows, market="totals", match_id="fixture-1",
            kickoff_utc="2026-10-24T12:00:00Z",
            analysis_at_utc="2026-10-24T11:00:00Z",
            allowed_bookmakers=["a", "b"], max_age_seconds=600,
        )
        self.assertFalse(result["eligible"])
        self.assertTrue(any("quote_after_cutoff" in row["reasons"]
                            for group in result["groups"]
                            for row in group["rejected_quotes"]))


if __name__ == "__main__":
    unittest.main()
