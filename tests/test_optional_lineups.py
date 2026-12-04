"""Regression contract: starting XI is optional, not an analysis gate."""
import unittest

from model import assess_input_quality, analyze


class OptionalLineupTests(unittest.TestCase):
    def fixture(self):
        return {
            "competition": "Test League",
            "fixture_date": "2026-10-20",
            "home_team": "Home FC",
            "away_team": "Away FC",
            "xg_home": 1.6,
            "xg_away": 1.1,
            "odds_1x2": {"H": 2.1, "D": 3.4, "A": 3.7},
            "injuries": {"source": "test"},
            "historical_matches": [],
            "totals": {},
            "asian_handicap": {},
        }

    def test_missing_lineups_not_listed_as_missing(self):
        quality = assess_input_quality(self.fixture())
        self.assertNotIn("lineups", quality["missing"])
        self.assertFalse(quality["evidence"]["lineups_supplied"])

    def test_lineups_do_not_change_probability_or_direction(self):
        match = self.fixture()
        without = analyze(match)
        with_lineups = analyze({**match, "lineups": {"home": ["A"], "away": ["B"]}})
        self.assertEqual(without["status"], "ANALYZED")
        self.assertEqual(without["probabilities"], with_lineups["probabilities"])
        self.assertEqual(without["direction_code"], with_lineups["direction_code"])

    def test_missing_xg_still_disclosed(self):
        match = self.fixture()
        match.pop("xg_home")
        quality = assess_input_quality(match)
        self.assertIn("verified_xg", quality["missing"])


if __name__ == "__main__":
    unittest.main()
