import unittest

from model import analyze


class SignalAuditTests(unittest.TestCase):
    def base_match(self):
        return {
            "competition": "Test League",
            "fixture_date": "2026-10-16",
            "home_team": "Home FC",
            "away_team": "Away FC",
            "xg_home": 2.8,
            "xg_away": 0.5,
            "odds_1x2": {"H": 5.0, "D": 4.0, "A": 1.5},
            "totals": {"2.5": {"over": 1.9, "under": 1.9}},
            "asian_handicap": {"line": -0.5, "home": 1.9, "away": 1.9},
        }

    def test_market_structure_conflict_is_flagged_without_reweighting(self):
        result = analyze(self.base_match())
        self.assertEqual(result["status"], "ANALYZED")
        audit = result["signal_audit"]
        self.assertEqual(audit["market_structural_conflict"], "MARKET_AND_STRUCTURE_DISAGREE")
        self.assertEqual(max(result["market_1x2"]["de_vigged_probabilities"],
                             key=result["market_1x2"]["de_vigged_probabilities"].get), "A")
        self.assertEqual(max(result["structural"]["probabilities"],
                             key=result["structural"]["probabilities"].get), "H")
        self.assertFalse(audit["probability_adjustment_applied"])
        self.assertAlmostEqual(sum(result["probabilities"].values()), 1.0, places=3)

    def test_signal_audit_always_discloses_draw_risk_and_margin(self):
        result = analyze(self.base_match())
        audit = result["signal_audit"]
        self.assertIn(audit["draw_risk"], {"ELEVATED", "STANDARD"})
        self.assertEqual(audit["direction_margin"], result["direction_margin"])
        self.assertIn("calibrated", audit["note"])

    def test_market_only_input_does_not_claim_structure_comparison(self):
        match = self.base_match()
        match.pop("xg_home")
        match.pop("xg_away")
        result = analyze(match)
        self.assertEqual(result["signal_audit"]["market_structural_conflict"],
                         "UNASSESSED_REQUIRES_BOTH_MARKET_AND_XG")


if __name__ == "__main__":
    unittest.main()
