"""Reject misleading one-sided 1X2 market movement and margin-only trends.

These quotes are synthetic RAW-byte-matched local captures. They do not
authenticate bookmaker publication time, independent sources or model value.
"""
import base64
import hashlib
import json
import unittest

from test_m100_opening_latest_audit import make_quotes, review


def modify(rows, bodies, capture_id, **prices):
    row = next(x for x in rows if x["capture_id"] == capture_id)
    obj = json.loads(base64.b64decode(bodies[capture_id]))
    obj.update(prices)
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    row.update(obj)
    row["source_body_sha256"] = hashlib.sha256(raw).hexdigest()
    bodies[capture_id] = base64.b64encode(raw).decode("ascii")


def add_middle(rows, bodies, book, **prices):
    original = next(x for x in rows if x["capture_id"] == book + "-0")
    body = json.loads(base64.b64decode(bodies[book + "-0"]))
    body.update(prices, observed_at_utc="2026-10-20T18:00:00Z",
                retrieved_at_utc="2026-10-20T18:00:00Z")
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    ident = book + "-middle"
    rows.append({**body, "capture_id": ident,
                 "source_body_sha256": hashlib.sha256(raw).hexdigest()})
    bodies[ident] = base64.b64encode(raw).decode("ascii")


class M100Relative1X2MarketMovementTests(unittest.TestCase):
    def test_unchanged_relative_probabilities_despite_raw_overround_movement(self):
        rows, bodies = make_quotes()
        for book in ("a", "b"):
            first = next(x for x in rows if x["capture_id"] == book + "-0")
            modify(rows, bodies, book + "-1",
                   **{side: first[side] / 1.1 for side in ("home", "draw", "away")})
        result = review(rows, bodies)
        self.assertTrue(result["eligible"], result["issues"])
        self.assertEqual(result["direction_consensus"]["status"], "UNANIMOUS_OBSERVED")
        self.assertEqual({r["signal"] for r in
                          result["direction_consensus"]["per_bookmaker"]},
                         {"RELATIVE_1X2_UNCHANGED"})
        for book in result["bookmakers"]:
            movement = book["relative_1x2_market_profile"]
            self.assertTrue(movement["all_three_class_prices_considered"])
            self.assertEqual(movement["movement_signature"], "RELATIVE_1X2_UNCHANGED")
            self.assertTrue(all(abs(v) < 1e-8 for v in
                                movement["latest_minus_earliest"].values()))
            self.assertNotEqual(book["price_change_latest_minus_earliest"]["home"], 0)
        self.assertFalse(result["production_ready"])

    def test_home_price_unchanged_does_not_hide_draw_away_movement(self):
        rows, bodies = make_quotes()
        for book in ("a", "b"):
            modify(rows, bodies, book + "-1", home=2.3, draw=2.7, away=5.0)
        result = review(rows, bodies)
        self.assertTrue(result["eligible"], result["issues"])
        for item in result["direction_consensus"]["per_bookmaker"]:
            self.assertEqual(item["signal"],
                             "RELATIVE_1X2_HOME_DOWN_DRAW_UP_AWAY_DOWN")
            self.assertEqual(item["basis"],
                             "same_company_de_vigged_three_class_price_profile")
        for item in result["bookmakers"]:
            self.assertEqual(item["price_change_latest_minus_earliest"]["home"], 0)
            profile = item["relative_1x2_market_profile"]
            self.assertGreater(profile["latest_minus_earliest"]["draw"], 0)
            self.assertLess(profile["latest_minus_earliest"]["away"], 0)
        self.assertFalse(result["direction_consensus"]["institutional_intent_inferred"])

    def test_different_relative_three_way_trends_are_not_unanimous(self):
        rows, bodies = make_quotes()
        modify(rows, bodies, "a-1", home=2.3, draw=2.7, away=5.0)
        modify(rows, bodies, "b-1", home=2.3, draw=5.0, away=2.7)
        result = review(rows, bodies)
        self.assertTrue(result["eligible"], result["issues"])
        self.assertEqual(result["direction_consensus"]["status"], "DIVERGENT_OBSERVED")
        self.assertEqual(len({r["signal"] for r in
                              result["direction_consensus"]["per_bookmaker"]}), 2)
        self.assertEqual(result["direction_consensus"]["betting_recommendation"], "NO_CALL")

    def test_monotone_raw_prices_can_hide_reversal_in_relative_probability(self):
        rows, bodies = make_quotes()
        for book in ("a", "b"):
            modify(rows, bodies, book + "-1", home=2.1, draw=2.7, away=3.5)
            add_middle(rows, bodies, book, home=2.2, draw=2.8, away=3.55)
        result = review(rows, bodies)
        self.assertTrue(result["eligible"], result["issues"])
        self.assertEqual(result["direction_consensus"]["status"],
                         "WITHHELD_NONMONOTONIC_OBSERVED_PATH")
        for book in result["bookmakers"]:
            path = book["observed_path_diagnostics"]
            self.assertFalse(path["observed_same_contract_price_reversal"])
            self.assertTrue(path["observed_1x2_relative_path_reversal"])
            self.assertTrue(path["sampled_path_nonmonotonic"])
        self.assertFalse(result["source_identity_authenticated"])

    def test_normal_1x2_three_side_change_reports_full_signature(self):
        rows, bodies = make_quotes()
        result = review(rows, bodies)
        self.assertTrue(result["eligible"], result["issues"])
        self.assertEqual(result["direction_consensus"]["status"], "UNANIMOUS_OBSERVED")
        signatures = {r["signal"] for r in result["direction_consensus"]["per_bookmaker"]}
        self.assertEqual(len(signatures), 1)
        self.assertNotIn("RELATIVE_1X2_UNCHANGED", signatures)
        for book in result["bookmakers"]:
            self.assertTrue(book["relative_1x2_market_profile"]
                            ["prices_are_bookmaker_quotes_not_model_probabilities"])
        self.assertFalse(result["upstream_independence_authenticated"])


if __name__ == "__main__":
    unittest.main()
