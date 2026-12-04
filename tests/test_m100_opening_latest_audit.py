"""Raw bookmaker history must never be mistaken for certified opening/closing odds."""
import base64
import copy
import hashlib
import json
import unittest

from market_validation.opening_latest_audit import audit_market_timeline
from m100_engine import analyze
from test_m100_engine import envelope


KICKOFF = "2026-10-23T00:00:00Z"
CUTOFF = "2026-10-21T10:00:00Z"
EARLY = "2026-10-20T09:50:00Z"
LATE = "2026-10-21T09:58:00Z"
MARKETS = {
    "1x2": ("home", "draw", "away"),
    "asian_handicap": ("home_odds", "away_odds"),
    "totals": ("over_odds", "under_odds"),
}


def make_quotes(market="1x2"):
    rows, bodies = [], {}
    for book, upstream in (("a", "source-a"), ("b", "source-b")):
        for i, when in enumerate((EARLY, LATE)):
            body = {
                "match_id": "target", "bookmaker_id": book,
                "upstream_group": upstream, "market": market,
                "period": "full_time", "odds_format": "decimal",
                "source_url": "https://" + book + ".example/market",
                "observed_at_utc": when, "retrieved_at_utc": when,
            }
            if market == "1x2":
                body.update(home=2.3 - 0.1 * i, draw=3.5 + .1 * i, away=3.6 + .2 * i)
            elif market == "asian_handicap":
                body.update(line=-.25 - .25 * i, line_basis="home",
                            line_role="main", home_odds=1.92 + .03 * i,
                            away_odds=1.92 - .03 * i)
            else:
                body.update(line=2.5 + .25 * i, line_role="main",
                            over_odds=1.9 + .04 * i, under_odds=1.95 - .04 * i)
            payload = json.dumps(body, separators=(",", ":"), sort_keys=True).encode()
            claim = {**body, "capture_id": f"{book}-{i}",
                     "source_body_sha256": hashlib.sha256(payload).hexdigest()}
            rows.append(claim)
            bodies[f"{book}-{i}"] = base64.b64encode(payload).decode("ascii")
    return rows, bodies


def review(rows, bodies, market="1x2", **policy):
    return audit_market_timeline(
        rows, raw_bodies=bodies, match_id="target",
        kickoff_utc=KICKOFF, analysis_at_utc=CUTOFF, market=market,
        allowed_bookmakers=["a", "b"], **policy)


class OddsTimelineTests(unittest.TestCase):
    def test_1x2_earliest_latest_are_not_certified_open_close(self):
        rows, raw = make_quotes()
        out = review(rows, raw)
        self.assertTrue(out["eligible"])
        self.assertEqual(out["status"], "DESCRIPTIVE_RAW_BYTES_BOUND_NOT_AUTHENTICATED")
        self.assertEqual(out["counted_declared_upstream_groups"], 2)
        self.assertFalse(out["source_identity_authenticated"])
        self.assertFalse(out["production_ready"])
        self.assertAlmostEqual(out["bookmakers"][0]["price_change_latest_minus_earliest"]["home"], -0.1)
        self.assertEqual(out["bookmakers"][0]["earliest_observed"]["observed_at_utc"], EARLY.replace("Z", "+00:00"))
        self.assertIn("not certified opening/closing", out["interpretation"])

    def test_ah_home_basis_main_line_change(self):
        rows, raw = make_quotes("asian_handicap")
        out = review(rows, raw, market="asian_handicap")
        self.assertTrue(out["eligible"])
        self.assertEqual([r["line_change_latest_minus_earliest"] for r in out["bookmakers"]], [-.25, -.25])

    def test_totals_quarter_line_change(self):
        rows, raw = make_quotes("totals")
        out = review(rows, raw, market="totals")
        self.assertTrue(out["eligible"])
        self.assertEqual([r["line_change_latest_minus_earliest"] for r in out["bookmakers"]], [.25, .25])

    def test_source_hash_mismatch(self):
        rows, raw = make_quotes()
        raw["a-0"] = base64.b64encode(b'{"forged": true}').decode()
        self.assertEqual(review(rows, raw)["status"], "REJECT")

    def test_quote_price_does_not_override_raw(self):
        rows, raw = make_quotes()
        rows[0]["home"] = 1.10
        out = review(rows, raw)
        self.assertFalse(out["eligible"])
        self.assertIn("raw_quote_price_mismatch", str(out["issues"]))

    def test_rehashing_another_fixture_does_not_pass(self):
        rows, raw = make_quotes()
        body = json.loads(base64.b64decode(raw["a-0"]))
        body["match_id"] = "other-fixture"
        content = json.dumps(body).encode()
        rows[0]["source_body_sha256"] = hashlib.sha256(content).hexdigest()
        raw["a-0"] = base64.b64encode(content).decode()
        self.assertFalse(review(rows, raw)["eligible"])

    def test_shared_upstream_not_two_independent_bookmakers(self):
        rows, raw = make_quotes()
        for row in rows:
            if row["bookmaker_id"] == "b":
                row["upstream_group"] = "source-a"
                source = json.loads(base64.b64decode(raw[row["capture_id"]]))
                source["upstream_group"] = "source-a"
                body = json.dumps(source).encode()
                row["source_body_sha256"] = hashlib.sha256(body).hexdigest()
                raw[row["capture_id"]] = base64.b64encode(body).decode()
        out = review(rows, raw)
        self.assertFalse(out["eligible"])
        self.assertIn("insufficient_distinct_declared_upstreams", out["issues"])

    def test_conflicting_same_timestamp_fails_closed(self):
        rows, raw = make_quotes()
        extra = copy.deepcopy(rows[0])
        extra["capture_id"] = "a-extra"
        raw["a-extra"] = raw["a-0"]
        rows.append(extra)
        self.assertFalse(review(rows, raw)["eligible"])

    def test_duplicate_capture_id_fails_closed(self):
        rows, raw = make_quotes()
        rows[1]["capture_id"] = rows[0]["capture_id"]
        self.assertFalse(review(rows, raw)["eligible"])

    def test_single_company_observation_is_not_timeline(self):
        rows, raw = make_quotes()
        rows = [r for r in rows if r["capture_id"] != "a-0"]
        self.assertFalse(review(rows, raw)["eligible"])

    def test_missing_complete_three_way_prices_fails(self):
        rows, raw = make_quotes()
        del rows[0]["draw"]
        self.assertFalse(review(rows, raw)["eligible"])

    def test_boolean_price_is_not_odds(self):
        rows, raw = make_quotes()
        rows[0]["home"] = True
        self.assertFalse(review(rows, raw)["eligible"])

    def test_line_must_be_quarter_goal_not_decimal_guess(self):
        rows, raw = make_quotes("asian_handicap")
        rows[0]["line"] = -.3
        self.assertFalse(review(rows, raw, market="asian_handicap")["eligible"])

    def test_alternate_line_is_not_main_line(self):
        rows, raw = make_quotes("totals")
        rows[0]["line_role"] = "alternate"
        self.assertFalse(review(rows, raw, market="totals")["eligible"])

    def test_stale_latest_blocked(self):
        rows, raw = make_quotes()
        self.assertFalse(review(rows, raw, max_latest_age_seconds=60)["eligible"])

    def test_source_clock_future_to_analysis_rejected(self):
        rows, raw = make_quotes()
        rows[0]["retrieved_at_utc"] = "2026-10-22T00:00:00Z"
        self.assertFalse(review(rows, raw)["eligible"])

    def test_unbounded_history_rejected(self):
        rows, raw = make_quotes()
        self.assertFalse(review(rows, raw, max_history_days=0)["eligible"])

    def test_noncanonical_base64_rejected(self):
        rows, raw = make_quotes()
        raw["a-0"] += "\n"
        self.assertFalse(review(rows, raw)["eligible"])

    def test_repeated_market_gives_distinct_move_diagnostics(self):
        results = {}
        for m in MARKETS:
            rows, raw = make_quotes(m)
            results[m] = review(rows, raw, market=m)
        self.assertTrue(all(x["eligible"] for x in results.values()))
        self.assertIsNone(results["1x2"]["bookmakers"][0]["line_change_latest_minus_earliest"])
        self.assertEqual(results["asian_handicap"]["bookmakers"][0]["line_change_latest_minus_earliest"], -.25)

    def test_engine_market_evidence_never_changes_xg_prediction(self):
        data = envelope()
        original = analyze(data)
        data["market_timeline"] = {}
        for market in MARKETS:
            rows, raw = make_quotes(market)
            data["market_timeline"][market] = {
                "quotes": rows, "raw_bodies": raw, "max_history_days": 30}
        result = analyze(data)
        self.assertEqual(result["research_forecast"], original["research_forecast"])
        # Timeline prices are deliberately different from market_quotes. The
        # new gate removes conflicting market comparisons but keeps xG intact.
        self.assertIsNone(result["market_comparison"]["1x2"])
        self.assertEqual(result["market_comparison"]["asian_handicap"], [])
        self.assertEqual(result["market_comparison"]["totals"], [])
        self.assertEqual(result["market_timeline_crosscheck"]["status"], "BLOCKED")
        self.assertTrue(result["market_timeline_does_not_affect_xg"])
        self.assertEqual(set(result["market_timeline_audits"]), set(MARKETS))
        self.assertTrue(all(v["eligible"] for v in result["market_timeline_audits"].values()))
        self.assertFalse(result["production_ready"])

    def test_bad_optional_market_evidence_never_changes_xg_or_makes_recommendations(self):
        data = envelope()
        original = analyze(data)
        data["market_timeline"] = {"1x2": {"quotes": [], "raw_bodies": {}}}
        newer = analyze(data)
        self.assertFalse(newer["market_timeline_audits"]["1x2"]["eligible"])
        self.assertEqual(newer["research_forecast"], original["research_forecast"])
        self.assertEqual(newer["direction"], "NO_CALL")
        self.assertFalse(newer["production_ready"])


if __name__ == "__main__":
    unittest.main()
