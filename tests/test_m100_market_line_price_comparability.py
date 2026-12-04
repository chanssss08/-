"""Ensure quoted price movements compare only the same market contract."""
import base64
import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone

from market_validation.opening_latest_audit import audit_market_timeline

BASE = datetime(2026, 10, 25, 9, tzinfo=timezone.utc)


def build(market, lines, *, beta_offset_hours=0, beta_lines=None):
    quotes, bodies = [], {}
    for bookmaker, upstream in (("alpha", "source-a"), ("beta", "source-b")):
        for number in range(2):
            stamp = BASE + timedelta(hours=number + (beta_offset_hours if bookmaker == "beta" else 0))
            item = {
                "match_id": "fixture-100",
                "bookmaker_id": bookmaker,
                "upstream_group": upstream,
                "source_url": "https://example.org/odds/" + bookmaker,
                "market": market,
                "period": "full_time",
                "odds_format": "decimal",
                "observed_at_utc": stamp.isoformat(),
                "retrieved_at_utc": stamp.isoformat(),
            }
            if market == "1x2":
                item.update(home=2.1 + 0.1 * number, draw=3.2, away=3.5)
            elif market == "totals":
                item.update(line=(beta_lines if bookmaker == "beta" and beta_lines is not None else lines)[number], line_role="main",
                            over_odds=1.8 + 0.1 * number, under_odds=2.0)
            else:
                item.update(line=lines[number], line_role="main", line_basis="home",
                            home_odds=1.8 + 0.1 * number, away_odds=2.0)
            raw = json.dumps(item, sort_keys=True).encode("utf-8")
            ident = bookmaker + str(number)
            bodies[ident] = base64.b64encode(raw).decode("ascii")
            quotes.append({**item, "capture_id": ident,
                           "source_body_sha256": hashlib.sha256(raw).hexdigest()})
    return audit_market_timeline(
        quotes, raw_bodies=bodies, match_id="fixture-100", market=market,
        kickoff_utc=(BASE + timedelta(hours=5)).isoformat(),
        analysis_at_utc=(BASE + timedelta(hours=2)).isoformat(),
        allowed_bookmakers=["alpha", "beta"], min_bookmakers=2)


class DifferentLinePricesTests(unittest.TestCase):
    def test_changed_total_line_reports_line_change_but_no_price_delta(self):
        result = build("totals", (2.5, 3.0))
        self.assertTrue(result["eligible"], result["issues"])
        for row in result["bookmakers"]:
            self.assertEqual(row["line_change_latest_minus_earliest"], 0.5)
            self.assertIsNone(row["price_change_latest_minus_earliest"])
            self.assertFalse(row["prices_directly_comparable"])
            self.assertEqual(row["price_change_limit"], "changed_main_line_not_same_contract")
            self.assertEqual(row["earliest_observed"]["prices"]["over_odds"], 1.8)
            self.assertAlmostEqual(row["latest_observed"]["prices"]["over_odds"], 1.9)

    def test_changed_handicap_line_reports_no_price_delta(self):
        result = build("asian_handicap", (-0.5, -0.75))
        self.assertTrue(result["eligible"], result["issues"])
        for row in result["bookmakers"]:
            self.assertEqual(row["line_change_latest_minus_earliest"], -0.25)
            self.assertIsNone(row["price_change_latest_minus_earliest"])

    def test_unchanged_line_permits_like_for_like_price_delta(self):
        result = build("totals", (2.5, 2.5))
        self.assertTrue(result["eligible"], result["issues"])
        for row in result["bookmakers"]:
            self.assertTrue(row["prices_directly_comparable"])
            self.assertIsNone(row["price_change_limit"])
            self.assertAlmostEqual(row["price_change_latest_minus_earliest"]["over_odds"], 0.1)

    def test_line_movement_consensus_unanimous(self):
        report = build("totals", (2.5, 3.0))
        consensus = report["direction_consensus"]
        self.assertEqual(consensus["status"], "UNANIMOUS_OBSERVED")
        self.assertEqual([x["signal"] for x in consensus["per_bookmaker"]],
                         ["LINE_UP", "LINE_UP"])
        self.assertFalse(consensus["institutional_intent_inferred"])
        self.assertEqual(consensus["betting_recommendation"], "NO_CALL")

    def test_same_line_price_consensus_separate_from_line_signal(self):
        report = build("asian_handicap", (-0.5, -0.5))
        consensus = report["direction_consensus"]
        self.assertEqual(consensus["status"], "UNANIMOUS_OBSERVED")
        self.assertEqual({x["signal"] for x in consensus["per_bookmaker"]},
                         {"FIRST_SIDE_PRICE_UP"})
        self.assertEqual({x["basis"] for x in consensus["per_bookmaker"]},
                         {"same_contract_first_side_decimal_price"})

    def test_stale_relative_bookmaker_snapshot_withholds_direction_consensus(self):
        report = build("totals", (2.5, 3.0), beta_offset_hours=-2)
        self.assertTrue(report["eligible"], report["issues"])
        consensus = report["direction_consensus"]
        self.assertEqual(consensus["status"], "WITHHELD_NONCONTEMPORANEOUS_QUOTES")
        self.assertEqual(consensus["latest_observation_span_seconds"], 7200)
        self.assertFalse(consensus["latest_observations_contemporaneous"])
        self.assertEqual(consensus["betting_recommendation"], "NO_CALL")

    def test_same_direction_but_distinct_current_main_lines_is_not_consensus(self):
        report = build("totals", (2.5, 3.0), beta_lines=(3.0, 3.5))
        self.assertTrue(report["eligible"], report["issues"])
        consensus = report["direction_consensus"]
        self.assertEqual(consensus["status"], "WITHHELD_DIFFERENT_MAIN_LINES")
        self.assertEqual(consensus["latest_main_lines"], [3.0, 3.5])
        self.assertFalse(consensus["latest_main_lines_comparable"])
        self.assertEqual(consensus["betting_recommendation"], "NO_CALL")

    def test_1x2_prices_have_no_line_contract(self):
        result = build("1x2", (None, None))
        self.assertTrue(result["eligible"], result["issues"])
        for row in result["bookmakers"]:
            self.assertTrue(row["prices_directly_comparable"])
            self.assertIsNone(row["line_change_latest_minus_earliest"])
            self.assertAlmostEqual(row["price_change_latest_minus_earliest"]["home"], 0.1)


if __name__ == "__main__":
    unittest.main()
