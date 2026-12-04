"""M100 integration for caller-proposed selections; the forecast must stay independent."""
import copy
import unittest

from m100_engine import analyze
from test_m100_engine import envelope


class DraftSelectionAuditTests(unittest.TestCase):
    def test_absent_draft_preserves_previous_schema(self):
        result = analyze(envelope())
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertNotIn("draft_selection_audit", result)

    def test_hard_conflict_is_reported_without_changing_forecast(self):
        base = envelope()
        first = analyze(base)
        draft = copy.deepcopy(base)
        draft["draft_selections"] = {
            "primary_1x2": "A",
            "asian_handicap": {"side": "home", "line": 0.5},
            "totals": {"side": "over", "line": 2.5},
            "score_picks": ["1-2"],
        }
        before = copy.deepcopy(draft)
        second = analyze(draft)
        self.assertEqual(first["research_forecast"], second["research_forecast"])
        self.assertEqual(first["market_comparison"], second["market_comparison"])
        self.assertEqual(draft, before)
        audit = second["draft_selection_audit"]
        self.assertEqual(audit["status"], "CONFLICT")
        self.assertIn("PRIMARY_1X2_AH_HARD_CONFLICT", audit["flags"])
        self.assertFalse(audit["recommendation_authorized"])
        self.assertFalse(audit["weights_modified"])
        self.assertFalse(second["production_ready"])

    def test_compatible_draft_not_authorized(self):
        data = envelope()
        data["draft_selections"] = {
            "primary_1x2": "H",
            "asian_handicap": {"side": "away", "line": 1.5},
            "totals": {"side": "under", "line": 3.5},
            "score_picks": ["1-0"],
        }
        audit = analyze(data)["draft_selection_audit"]
        self.assertEqual(audit["status"], "CHECKED")
        self.assertFalse(audit["recommendation_authorized"])
        self.assertEqual(audit["selection_source"], "CALLER_UNVERIFIED")

    def test_malformed_draft_fails_closed(self):
        data = envelope()
        data["draft_selections"] = {"primary_1x2": "H",
                                    "asian_handicap": {"side": "home", "line": 0.3}}
        result = analyze(data)
        self.assertEqual(result["draft_selection_audit"]["status"], "REJECT")
        self.assertIn("INVALID_DRAFT_SELECTION_FORMAT",
                      result["draft_selection_audit"]["flags"])

    def test_draft_does_not_unblock_history(self):
        data = envelope()
        data["history"] = []
        data["draft_selections"] = {"primary_1x2": "H", "score_picks": ["1-0"]}
        result = analyze(data)
        self.assertEqual(result["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertEqual(result["draft_selection_audit"]["status"], "CHECKED")
        self.assertFalse(result["draft_selection_audit"]["recommendation_authorized"])


if __name__ == "__main__":
    unittest.main()
