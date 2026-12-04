"""Preserve upstream optional-XI policy at the strict public entry."""
import unittest

from engine import analyze
from prematch_fixtures import AS_OF, POLICY, complete, rehash


class OptionalPrematchLineupsTests(unittest.TestCase):
    def test_missing_lineups_and_binding_are_allowed(self):
        row = complete()
        baseline = analyze(row, analysis_at_utc=AS_OF, market_policy=POLICY)
        del row["lineups"]
        del row["evidence"]["lineups"]
        result = analyze(row, analysis_at_utc=AS_OF, market_policy=POLICY)
        self.assertTrue(result["model_eligible"])
        self.assertEqual(baseline["probabilities"], result["probabilities"])
        self.assertNotIn("lineups", result["input_gate"]["bound_fields"])
        self.assertFalse(result["production_ready"])

    def test_supplied_invalid_lineups_are_not_silently_ignored(self):
        row = complete()
        row["lineups"]["home_xi"] = ["player"]
        rehash(row)
        result = analyze(row, analysis_at_utc=AS_OF, market_policy=POLICY)
        self.assertFalse(result["model_eligible"])
        self.assertEqual(result["direction"], "NO_CALL")

    def test_missing_injuries_still_blocks_without_lineups(self):
        row = complete()
        del row["lineups"]
        del row["evidence"]["lineups"]
        del row["injuries"]
        result = analyze(row, analysis_at_utc=AS_OF, market_policy=POLICY)
        self.assertFalse(result["model_eligible"])
        self.assertIsNone(result["probabilities"])
