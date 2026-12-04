import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import unittest
from scripts.build_postmatch_audit_ledger import fixture_key, fixture_only_key

class TestPostmatchAuditLedger(unittest.TestCase):
    def test_match_id_has_priority(self):
        row = {"match_id": "abc", "date": "2025-01-01", "league": "x", "home_team": "A", "away_team": "B"}
        self.assertEqual(fixture_key(row), ("id", "abc"))

    def test_exact_fixture_key(self):
        row = {"date": "2025-01-01T15:00:00Z", "league": "League", "home_team": "Home", "away_team": "Away"}
        self.assertEqual(fixture_key(row), ("fixture", "2025-01-01", "league", "home", "away"))

    def test_fixture_fallback_ignores_provider_match_id(self):
        row = {"match_id": "provider-2", "date": "2025-01-01", "league": "League",
               "home_team": "Home", "away_team": "Away"}
        self.assertEqual(fixture_only_key(row),
                         ("fixture", "2025-01-01", "league", "home", "away"))

    def test_missing_key_is_not_guessed(self):
        self.assertIsNone(fixture_key({"date": "2025-01-01", "home_team": "Home"}))

if __name__ == "__main__":
    unittest.main()
