import copy
import unittest

from m100_engine import analyze, settlement_projection
from source_reconciliation import reconcile_claims, claim_sha256
from test_historical_model import TARGET, ASOF, CONFIG, history


def claims(group_b="group-b", change=None):
    rows = []
    values = {"competition_id": "league-id", "home_team_id": "h-id", "away_team_id": "a-id", "kickoff_utc": TARGET["kickoff_utc"]}
    for provider, group in (("provider-a", "group-a"), ("provider-b", group_b)):
        for field, value in values.items():
            if change and provider == "provider-b" and field in change:
                value = change[field]
            rows.append({"match_id": TARGET["match_id"], "field": field, "value": value,
                         "value_sha256": claim_sha256(value), "provider_id": provider, "upstream_group": group,
                         "source_url": f"https://{provider}.example/fixture", "source_pointer": "/fixture/" + field,
                         "source_body_sha256": "a" * 64, "observed_at_utc": "2026-10-21T09:50:00Z",
                         "retrieved_at_utc": "2026-10-21T09:51:00Z"})
    return rows


def envelope():
    target = {**TARGET, "competition_id": "league-id", "home_team_id": "h-id", "away_team_id": "a-id"}
    quotes = {"1x2": [], "asian_handicap": [], "totals": []}
    for book in ("a", "b"):
        base = {"match_id": TARGET["match_id"], "bookmaker_id": book, "period": "full_time", "odds_format": "decimal",
                "observed_at_utc": "2026-10-21T09:58:00Z", "retrieved_at_utc": "2026-10-21T09:59:00Z",
                "source_url": f"https://{book}.example/odds"}
        quotes["1x2"].append({**base, "market": "1x2", "home": 2.0, "draw": 3.5, "away": 4.0})
        quotes["asian_handicap"].append({**base, "market": "asian_handicap", "line": -.25,
                                          "line_basis": "home", "home_odds": 1.9, "away_odds": 1.95})
        quotes["totals"].append({**base, "market": "totals", "line": 2.25, "over_odds": 1.9, "under_odds": 1.95})
    return {"target": target, "analysis_at_utc": ASOF, "history": history(), "history_config": CONFIG,
            "source_claims": claims(), "market_quotes": quotes,
            "market_policy": {"allowed_bookmakers": ["a", "b"], "max_quote_age_seconds": 600}}


class M100EngineTests(unittest.TestCase):
    def test_full_research_entry_keeps_model_and_market_separate(self):
        data = envelope()
        before = copy.deepcopy(data)
        result = analyze(data)
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertTrue(result["source_reconciliation"]["declared_fixture_consensus"])
        self.assertFalse(result["source_reconciliation"]["upstream_independence_verified"])
        self.assertIsNotNone(result["market_comparison"]["1x2"])
        self.assertEqual(len(result["market_comparison"]["totals"]), 2)
        self.assertFalse(result["market_comparison"]["probability_blending_applied"])
        self.assertEqual(result["direction"], "NO_CALL")
        self.assertEqual(data, before)

    def test_market_change_does_not_change_independent_prediction(self):
        first = analyze(envelope())
        data = envelope()
        for q in data["market_quotes"]["1x2"]:
            q.update(home=1.1, draw=10, away=20)
        second = analyze(data)
        self.assertEqual(first["research_forecast"], second["research_forecast"])
        self.assertNotEqual(first["market_comparison"]["1x2"], second["market_comparison"]["1x2"])

    def test_unknown_quote_time_blocks_comparison_not_history(self):
        data = envelope()
        data["market_quotes"]["1x2"][0].pop("observed_at_utc")
        result = analyze(data)
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertIsNone(result["market_comparison"]["1x2"])

    def test_missing_period_cannot_be_compared_as_full_time(self):
        data = envelope()
        data["market_quotes"]["1x2"][0].pop("period")
        self.assertIsNone(analyze(data)["market_comparison"]["1x2"])

    def test_same_upstream_on_two_domains_is_not_two_votes(self):
        result = reconcile_claims(claims("group-a"), match_id=TARGET["match_id"], analysis_at_utc=ASOF)
        self.assertFalse(result["declared_fixture_consensus"])

    def test_conflicting_and_wrong_target_fixture_are_visible(self):
        data = envelope()
        data["source_claims"] = claims(change={"home_team_id": "other"})
        self.assertEqual(analyze(data)["source_reconciliation"]["status"], "SOURCE_CONFLICT")
        data = envelope()
        data["target"]["home_team_id"] = "other"
        self.assertEqual(analyze(data)["source_reconciliation"]["status"], "SOURCE_TARGET_MISMATCH")

    def test_claim_value_tampering_does_not_pass(self):
        data = claims()
        data[0]["value"] = "tampered"
        result = reconcile_claims(data, match_id=TARGET["match_id"], analysis_at_utc=ASOF)
        self.assertFalse(result["declared_fixture_consensus"])
        self.assertEqual(len(result["rejected_claims"]), 1)

    def test_quarter_line_settlements_are_not_binary_probabilities(self):
        # A deterministic 1-0 score: home -0.25 wins; total over 1.25 loses half.
        matrix = [[0.0, 0.0], [1.0, 0.0]]
        handicap = settlement_projection(matrix, "asian_handicap", -.25, {"home": 2.0, "away": 2.0})
        self.assertEqual(handicap["home"]["win"], 1)
        totals = settlement_projection(matrix, "totals", 1.25, {"over": 2.0, "under": 2.0})
        self.assertEqual(totals["over"]["half_loss"], 1)
        self.assertEqual(totals["over"]["theoretical_net_per_unit"], -.5)
        self.assertEqual(totals["under"]["half_win"], 1)

    def test_malformed_input_does_not_synthesize_a_forecast(self):
        result = analyze(None)
        self.assertEqual(result["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertIsNone(result["research_forecast"]["probabilities"])
