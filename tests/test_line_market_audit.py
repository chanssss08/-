import copy
import unittest

from market_validation.line_market_audit import audit_line_quotes
from test_market_audit import quote


def line_quote(name="synthetic-a", market="asian_handicap", **changes):
    row = quote(name)
    for side in ("home", "draw", "away"):
        row.pop(side)
    row.update(market=market, period="full_time", odds_format="decimal")
    if market == "asian_handicap":
        row.update(line=-.25, line_basis="home", home_odds=1.95, away_odds=1.91)
    else:
        row.update(line=2.5, over_odds=1.9, under_odds=1.95)
    row.update(changes)
    return row


def run(rows, market="asian_handicap", **changes):
    config = dict(market=market, match_id="synthetic-001",
                  kickoff_utc="2026-10-19T12:00:00Z", analysis_at_utc="2026-10-19T11:00:00Z",
                  allowed_bookmakers=["synthetic-a", "synthetic-b"], max_age_seconds=600)
    config.update(changes)
    return audit_line_quotes(rows, **config)


class LineMarketTests(unittest.TestCase):
    def test_same_handicap_line_passes(self):
        out = run([line_quote(), line_quote("synthetic-b")])
        self.assertTrue(out["eligible"])
        summary = out["groups"][0]["summary"]
        self.assertAlmostEqual(sum(summary["mean_normalized_price_weights"].values()), 1)
        self.assertNotIn("mean_normalized_implied_probabilities", summary)

    def test_totals_same_line_passes(self):
        out = run([line_quote(market="totals"), line_quote("synthetic-b", market="totals")], market="totals")
        self.assertTrue(out["eligible"])
        self.assertEqual(out["groups"][0]["line"], 2.5)

    def test_different_lines_not_combined(self):
        out = run([line_quote(), line_quote("synthetic-b", line=-.5)])
        self.assertFalse(out["eligible"])
        self.assertEqual(len(out["groups"]), 2)

    def test_opposite_handicap_signs_not_combined(self):
        self.assertFalse(run([line_quote(), line_quote("synthetic-b", line=.25)])["eligible"])

    def test_only_qualifying_group_passes(self):
        out = run([line_quote(), line_quote("synthetic-b"), line_quote(line=-.5)])
        self.assertTrue(out["eligible"])
        self.assertEqual(sum(g["eligible"] for g in out["groups"]), 1)

    def test_invalid_lines_rejected(self):
        for line in (True, None, -.3, float("nan"), float("inf"), 1e308):
            with self.subTest(line=line):
                self.assertFalse(run([line_quote(line=line), line_quote("synthetic-b")])["eligible"])

    def test_nonpositive_totals_rejected(self):
        for line in (0, -.25):
            self.assertFalse(run([line_quote(market="totals", line=line)], market="totals")["eligible"])

    def test_zero_handicap_and_numeric_string_accepted(self):
        self.assertTrue(run([line_quote(line=0), line_quote("synthetic-b", line="0")])["eligible"])

    def test_period_format_and_basis_must_be_explicit(self):
        for change in ({"period": "first_half"}, {"odds_format": "hong_kong"},
                       {"line_basis": "away"}, {"market": "totals"}):
            self.assertFalse(run([line_quote(**change), line_quote("synthetic-b")])["eligible"])

    def test_bad_two_way_prices_rejected(self):
        out = run([line_quote(home_odds=True), line_quote("synthetic-b")])
        self.assertFalse(out["eligible"])
        self.assertIn("invalid_two_way_prices", out["groups"][0]["rejected_quotes"][0]["reasons"])

    def test_original_indices_preserved(self):
        out = run([None, line_quote(), line_quote("synthetic-b", home_odds=None)])
        group = out["groups"][0]
        self.assertEqual(group["selected_quotes"][0]["input_index"], 1)
        self.assertEqual(group["rejected_quotes"][0]["index"], 2)

    def test_time_and_event_checks_still_apply(self):
        for change in ({"match_id": "other"}, {"retrieved_at_utc": "2026-10-19T11:01:00Z"},
                       {"observed_at_utc": "2026-10-19T09:00:00Z"}):
            self.assertFalse(run([line_quote(**change), line_quote("synthetic-b")])["eligible"])

    def test_conflict_is_scoped_to_same_line(self):
        out = run([line_quote(), line_quote(home_odds=2.1), line_quote("synthetic-b"),
                   line_quote(line=-.5), line_quote("synthetic-b", line=-.5)])
        groups = {group["line"]: group for group in out["groups"]}
        self.assertFalse(groups[-.25]["eligible"])
        self.assertTrue(groups[-.5]["eligible"])

    def test_bad_configuration_returns_reject(self):
        for changes in ({"market": "unknown"}, {"market": []}, {"min_bookmakers": 1},
                        {"max_age_seconds": False}, {"allowed_bookmakers": []}):
            self.assertEqual(run([], **changes)["status"], "REJECT")
        self.assertEqual(run(None)["status"], "REJECT")

    def test_input_not_mutated(self):
        rows = [line_quote(), line_quote("synthetic-b")]
        before = copy.deepcopy(rows)
        run(rows)
        self.assertEqual(rows, before)
