import copy
import unittest
from market_validation.market_audit import audit_1x2_quotes


def quote(name="synthetic-a", **changes):
    return {"match_id": "synthetic-001", "bookmaker_id": name,
            "observed_at_utc": "2026-10-19T10:55:00Z",
            "retrieved_at_utc": "2026-10-19T10:56:00Z",
            "source_url": "https://example.com/quotes",
            "home": 2.1, "draw": 3.2, "away": 3.6, **changes}


def audit(quotes=None, **changes):
    config = {"match_id": "synthetic-001", "kickoff_utc": "2026-10-19T12:00:00Z",
              "analysis_at_utc": "2026-10-19T11:00:00Z",
              "allowed_bookmakers": ["synthetic-a", "synthetic-b"],
              "max_age_seconds": 600}
    config.update(changes)
    return audit_1x2_quotes(quotes if quotes is not None else [quote(), quote("synthetic-b")], **config)


class MarketAuditTests(unittest.TestCase):
    def test_complete_pair_and_probability_sum(self):
        out = audit()
        self.assertTrue(out["eligible"])
        self.assertFalse(out["production_ready"])
        self.assertAlmostEqual(sum(out["summary"]["mean_normalized_implied_probabilities"].values()), 1)

    def test_duplicate_rows_not_independent_companies(self):
        self.assertFalse(audit([quote(), quote()])["eligible"])

    def test_latest_quote_selected_even_if_input_unsorted(self):
        latest = quote(home=2.3)
        older = quote(observed_at_utc="2026-10-19T10:54:00Z")
        out = audit([latest, older, quote("synthetic-b")])
        self.assertEqual(out["selected_quotes"][0]["prices"]["home"], 2.3)

    def test_conflicting_same_time_excludes_company(self):
        out = audit([quote(), quote(home=2.3), quote("synthetic-b")])
        self.assertFalse(out["eligible"])
        self.assertEqual(out["excluded_bookmakers"][0]["reason"], "conflicting_snapshot")

    def test_invalid_prices_rejected(self):
        for price in (True, None, 1, float("nan"), float("inf"), 10 ** 1000):
            with self.subTest(price=str(price)[:20]):
                self.assertFalse(audit([quote(home=price), quote("synthetic-b")])["eligible"])

    def test_wrong_event_rejected(self):
        self.assertFalse(audit([quote(match_id="another"), quote("synthetic-b")])["eligible"])

    def test_stale_and_future_quotes_rejected(self):
        for changes in ({"observed_at_utc": "2026-10-19T10:49:59Z"},
                        {"retrieved_at_utc": "2026-10-19T11:00:01Z"},
                        {"observed_at_utc": "2026-10-19T10:57:00Z"}):
            self.assertFalse(audit([quote(**changes), quote("synthetic-b")])["eligible"])

    def test_age_boundary_accepted(self):
        out = audit([quote(observed_at_utc="2026-10-19T10:50:00Z"), quote("synthetic-b")])
        self.assertTrue(out["eligible"])

    def test_timezone_equivalence(self):
        self.assertTrue(audit([quote(observed_at_utc="2026-10-19T18:55:00+08:00"), quote("synthetic-b")])["eligible"])

    def test_allowlist_and_source_url(self):
        for changes in ({"bookmaker_id": "unknown"}, {"source_url": "https://"}):
            self.assertFalse(audit([quote(**changes), quote("synthetic-b")])["eligible"])

    def test_bad_configuration_fails_closed(self):
        for changes in ({"max_age_seconds": True}, {"max_age_seconds": 0},
                        {"min_bookmakers": 1}, {"allowed_bookmakers": []},
                        {"analysis_at_utc": "2026-10-19T12:00:00Z"}):
            self.assertEqual(audit(**changes)["status"], "REJECT")

    def test_invalid_container_and_invalid_rows(self):
        self.assertEqual(audit("bad")["status"], "REJECT")
        self.assertFalse(audit([None, {}, 1])["eligible"])

    def test_input_not_mutated(self):
        rows = [quote(), quote("synthetic-b")]
        before = copy.deepcopy(rows)
        audit(rows)
        self.assertEqual(rows, before)
