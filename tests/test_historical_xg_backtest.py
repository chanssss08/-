from __future__ import annotations
import unittest
from scripts.backtest_historical_xg import fixture_identity

class HistoricalXGIdentityTests(unittest.TestCase):
    def test_identity_separates_league_and_season(self):
        a={"season":"2024-25","league":"league_a","date":"2025-01-01","home_team":"Man City","away_team":"Arsenal","match_id":"1"}
        self.assertNotEqual(fixture_identity(a),fixture_identity({**a,"league":"league_b"}))
        self.assertNotEqual(fixture_identity(a),fixture_identity({**a,"season":"2023-24"}))
    def test_identity_normalizes_team_aliases(self):
        a={"season":"2024-25","league":"league_a","date":"2025-01-01","home_team":"Man City","away_team":"Arsenal"}
        self.assertEqual(fixture_identity(a),fixture_identity({**a,"home_team":"Manchester City"}))

if __name__=="__main__": unittest.main()
