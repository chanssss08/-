import unittest

from scripts.backtest_market_odds import fixture_identity_key, fixture_key, market_probabilities, normalize_team, unmatched_team_audit


class MarketOddsBaselineTests(unittest.TestCase):
    def test_market_probabilities_remove_overround_proportionally(self):
        probs = market_probabilities({"home": 2.0, "draw": 3.5, "away": 4.0})
        self.assertAlmostEqual(sum(probs.values()), 1.0, places=12)
        self.assertGreater(probs["H"], probs["D"])
        self.assertGreater(probs["D"], probs["A"])

    def test_rejects_invalid_market_odds(self):
        self.assertIsNone(market_probabilities({"home": 2.0, "draw": None, "away": 4.0}))
        self.assertIsNone(market_probabilities({"home": 1.0, "draw": 3.0, "away": 4.0}))

    def test_normalizes_common_team_aliases(self):
        self.assertEqual(normalize_team("AFC Bournemouth"), normalize_team("Bournemouth"))
        self.assertEqual(normalize_team("Man City"), normalize_team("Manchester City"))
        self.assertEqual(normalize_team("Bayern Munich"), normalize_team("Bayern München"))
        self.assertEqual(normalize_team("Leicester"), normalize_team("Leicester City"))
        self.assertEqual(normalize_team("Tottenham"), normalize_team("Tottenham Hotspur"))
        self.assertEqual(normalize_team("Marseille"), normalize_team("Olympique de Marseille"))
        self.assertEqual(normalize_team("Atalanta"), normalize_team("Atalanta BC"))
        self.assertEqual(normalize_team("Inter"), normalize_team("FC Internazionale Milano"))
        self.assertEqual(normalize_team("Espanyol"), normalize_team("RCD Espanyol de Barcelona"))
        self.assertEqual(normalize_team("Rayo Vallecano"), normalize_team("Rayo Vallecano de Madrid"))
        self.assertEqual(normalize_team("Olympique Marseille"), normalize_team("Marseille"))
        self.assertEqual(normalize_team("Espanyol"), normalize_team("Espanyol Barcelona"))
        self.assertEqual(normalize_team("Chievo"), normalize_team("Chievo Verona"))
        self.assertEqual(normalize_team("Bor. Mönchengladbach"), normalize_team("M'gladbach"))
        self.assertEqual(normalize_team("Hannover 96"), normalize_team("Hannover"))
        self.assertEqual(normalize_team("Fortuna Düsseldorf"), normalize_team("Dusseldorf"))
        self.assertEqual(normalize_team("Espanol"), normalize_team("Espanyol Barcelona"))
        self.assertEqual(normalize_team("Vallecano"), normalize_team("Rayo Vallecano"))
        self.assertEqual(normalize_team("Hamburg"), normalize_team("Hamburger SV"))
        self.assertEqual(normalize_team("Oviedo"), normalize_team("Real Oviedo"))
        self.assertEqual(normalize_team("Pisa"), normalize_team("Pisa Sporting Club"))
        self.assertEqual(normalize_team("Pisa"), normalize_team("AC Pisa 1909"))
        self.assertEqual(normalize_team("Stade Brestois 29"), normalize_team("Brest"))
        self.assertEqual(normalize_team("SC Paderborn 07"), normalize_team("Paderborn"))
        self.assertEqual(normalize_team("Leeds"), normalize_team("Leeds United FC"))
        self.assertEqual(normalize_team("Bielefeld"), normalize_team("Arminia Bielefeld"))
        self.assertEqual(normalize_team("SV Werder Bremen"), normalize_team("Werder Bremen"))
        self.assertEqual(normalize_team("UC Sampdoria"), normalize_team("Sampdoria"))
        self.assertEqual(normalize_team("Club Atlético de Madrid"), normalize_team("Ath Madrid"))
        self.assertEqual(normalize_team("ESTAC Troyes"), normalize_team("Troyes"))
        self.assertEqual(normalize_team("Clermont Foot 63"), normalize_team("Clermont"))
        self.assertEqual(normalize_team("SpVgg Greuther Fürth 1903"), normalize_team("Greuther Furth"))
        self.assertEqual(normalize_team("US Salernitana 1919"), normalize_team("Salernitana"))
        self.assertEqual(normalize_team("VfL Bochum 1848"), normalize_team("Bochum"))
        self.assertEqual(normalize_team("Nott'm Forest"), normalize_team("Nottingham Forest FC"))
        self.assertEqual(normalize_team("AJ Auxerre"), normalize_team("Auxerre"))
        self.assertEqual(normalize_team("Luton"), normalize_team("Luton Town FC"))
        self.assertEqual(normalize_team("Stade Rennais FC 1901"), normalize_team("Rennes"))
        self.assertEqual(normalize_team("SV Darmstadt 98"), normalize_team("Darmstadt"))
        self.assertEqual(normalize_team("Racing Club de Lens"), normalize_team("Lens"))
        self.assertEqual(normalize_team("RC Strasbourg Alsace"), normalize_team("Strasbourg"))
        self.assertEqual(normalize_team("FC St. Pauli 1910"), normalize_team("St Pauli"))

    def test_unmatched_team_audit_groups_source_aliases(self):
        rows = [
            {"season": "2021-22", "league": "france_ligue_1", "home_team": "Paris SG", "away_team": "Troyes"},
            {"season": "2021-22", "league": "france_ligue_1", "home_team": "Paris SG", "away_team": "ESTAC Troyes"},
        ]
        audit = unmatched_team_audit(rows)
        paris = next(
            item for item in audit
            if item["side"] == "home" and item["normalized_name"] == "paris saint germain"
        )
        self.assertEqual(paris["source_names"][0]["name"], "Paris SG")
        self.assertEqual(paris["source_names"][0]["unmatched_occurrences"], 2)

    def test_fixture_key_keeps_date_league_and_season(self):
        left = {"season": "2024-25", "league": "england_premier_league", "date": "2025-05-25",
                "home_team": "AFC Bournemouth", "away_team": "Man City"}
        right = {"season": "2024-25", "league": "england_premier_league", "date": "2025-05-25",
                 "home_team": "Bournemouth", "away_team": "Manchester City"}
        self.assertEqual(fixture_key(left), fixture_key(right))

    def test_fixture_identity_key_allows_date_discrepancy_only(self):
        left = {"season": "2018-19", "league": "france_ligue_1", "date": "2018-08-10",
                "home_team": "Olympique de Marseille", "away_team": "Toulouse FC"}
        right = {"season": "2018-19", "league": "france_ligue_1", "date": "2018-08-11",
                 "home_team": "Marseille", "away_team": "Toulouse"}
        self.assertNotEqual(fixture_key(left), fixture_key(right))
        self.assertEqual(fixture_identity_key(left), fixture_identity_key(right))


if __name__ == "__main__":
    unittest.main()
