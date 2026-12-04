"""P2.0 cup applicability: source-bound stage, never rewrite research probabilities."""
import copy
import unittest

from m100_cup_context_guard import audit_cup_context, is_cup_competition
from m100_engine import analyze
from test_m100_engine import envelope

ASOF = "2026-10-21T10:00:00Z"
KICKOFF = "2026-10-23T19:00:00Z"
TARGET = {"competition": "EFL Trophy", "match_id": "cup-001",
          "kickoff_utc": KICKOFF}


def context(home="qualified", away="contending", stage="group_final"):
    fields = {"stage": stage, "home_stakes": home, "away_stakes": away}
    claims = []
    for field, value in fields.items():
        claims.append({"field": field, "value": value,
                       "observed_at_utc": "2026-10-21T09:00:00Z",
                       "retrieved_at_utc": "2026-10-21T09:30:00Z",
                       "source_url": "https://league.example/standings",
                       "source_body_sha256": "a" * 64})
    return {"match_id": TARGET["match_id"], "claims": claims}


class M100CupDecisionScopeTests(unittest.TestCase):
    def test_cup_names_and_league_ignored(self):
        for name in ("EFL Trophy", "J.League Cup", "英锦赛", "ルヴァンカップ"):
            self.assertTrue(is_cup_competition(name))
        self.assertFalse(is_cup_competition("english_premier_league"))
        self.assertFalse(audit_cup_context(
            {**TARGET, "competition": "english_premier_league"},
            None, analysis_at_utc=ASOF)["cup_applicability_guard_applied"])

    def test_cup_missing_context_is_insufficient_never_inferred(self):
        result = audit_cup_context(TARGET, None, analysis_at_utc=ASOF)
        self.assertEqual(result["status"],
                         "INSUFFICIENT_OR_CONFLICTING_PREMATCH_CUP_EVIDENCE")
        self.assertIn("missing_or_unbound_cup_phase_context", result["issues"])
        self.assertFalse(result["recommendation_authorized"])
        self.assertEqual(result["selection_recommendation"], "NO_CALL")

    def test_source_matched_group_stakes_still_only_research(self):
        doc = audit_cup_context(TARGET, context(), analysis_at_utc=ASOF)
        self.assertEqual(doc["status"], "PREMATCH_CUP_DECLARATIONS_CONSISTENT_RESEARCH_ONLY")
        self.assertEqual(doc["declared_stakes"],
                         {"home_stakes": "qualified", "away_stakes": "contending"})
        self.assertFalse(doc["model_probability_adjustment_applied"])
        self.assertFalse(doc["recommendation_authorized"])
        self.assertTrue(doc["group_qualification_does_not_imply_must_win"])

    def test_legacy_source_claims_after_cutoff_rejected(self):
        row = context()
        row["claims"][0]["retrieved_at_utc"] = "2026-10-21T11:00:00Z"
        result = audit_cup_context(TARGET, row, analysis_at_utc=ASOF)
        self.assertTrue(any(s.startswith("missing_or_late_source_bound")
                            for s in result["issues"]))
        self.assertEqual(result["status"],
                         "INSUFFICIENT_OR_CONFLICTING_PREMATCH_CUP_EVIDENCE")

    def test_conflicting_official_stakes_claims_rejected(self):
        row = context()
        extra = copy.deepcopy(row["claims"][1])
        extra["value"] = "eliminated"
        row["claims"].append(extra)
        result = audit_cup_context(TARGET, row, analysis_at_utc=ASOF)
        self.assertIn("conflicting_cup_claim:home_stakes", result["issues"])
        self.assertFalse(result["recommendation_authorized"])

    def test_unknown_group_stakes_are_not_must_win(self):
        result = audit_cup_context(TARGET, context(home="unknown"),
                                   analysis_at_utc=ASOF)
        self.assertIn("unresolved_cup_stakes_not_equivalent_to_winning_urgency",
                      result["issues"])

    def test_two_leg_cup_is_different_phase_and_no_draw_bonus(self):
        result = audit_cup_context(TARGET, context(stage="first_leg"),
                                   analysis_at_utc=ASOF)
        self.assertIn("TWO_LEG", result["phase"])
        self.assertFalse(result["model_probability_adjustment_applied"])

    def test_cup_result_never_uses_lineups_or_after_match_injury_appearance(self):
        row = context()
        row["claims"].append({
            "field": "injury_absence_proven_by_postmatch_substitution",
            "value": True, "retrieved_at_utc": "2026-11-12T00:00:00Z"})
        result = audit_cup_context(TARGET, row, analysis_at_utc=ASOF)
        self.assertEqual(result["status"],
                         "INSUFFICIENT_OR_CONFLICTING_PREMATCH_CUP_EVIDENCE")
        self.assertFalse(result["injury_claims_used_as_confirmed_absence"])
        self.assertFalse(result["rotation_inferred_from_result_or_lineup"])

    def test_malformed_nonstring_claim_does_not_crash_or_pass(self):
        for bad in ([], {}, None, 42):
            with self.subTest(bad=bad):
                row = context()
                row["claims"][0]["value"] = bad
                result = audit_cup_context(TARGET, row, analysis_at_utc=ASOF)
                self.assertIn("invalid_cup_stage_or_stakes_claim:0", result["issues"])
                self.assertFalse(result["recommendation_authorized"])

    def test_invalid_source_url_and_after_kickoff_claim_rejected(self):
        for url in ("https://", "https://user:pass@example.com/statement", "https://[broken"):
            with self.subTest(url=url):
                row = context()
                row["claims"][0]["source_url"] = url
                self.assertIn("missing_or_late_source_bound_cup_claim:0",
                              audit_cup_context(TARGET, row,
                                                analysis_at_utc=ASOF)["issues"])

    def test_1x2_and_market_comparison_suppressed_for_cup_without_reweighting(self):
        row = envelope()
        baseline = analyze(row)
        self.assertEqual(baseline["status"], "RESEARCH_ANALYZED")
        original = copy.deepcopy(row)
        row["target"]["competition"] = "EFL Trophy"
        for item in row["history"]:
            item["competition"] = "EFL Trophy"
        cup = analyze(row)
        self.assertEqual(cup["status"], "RESEARCH_ANALYZED")
        self.assertTrue(cup["cup_competition_context_audit"]["cup_applicability_guard_applied"])
        self.assertFalse(cup["cup_directional_recommendation_eligible"])
        self.assertEqual(cup["research_forecast"]["direction"], "NO_CALL")
        self.assertTrue(cup["research_forecast"]["cup_directional_selection_suppressed"])
        self.assertIsNone(cup["market_comparison"]["1x2"])
        self.assertEqual(cup["market_comparison"]["totals"], [])
        self.assertEqual(cup["research_forecast"]["probabilities"],
                         baseline["research_forecast"]["probabilities"])
        self.assertEqual(original, envelope())

    def test_league_behavior_not_changed(self):
        row = envelope()
        result = analyze(row)
        self.assertNotIn("cup_competition_context_audit", result)
        self.assertIsNotNone(result["market_comparison"]["1x2"])
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")


if __name__ == "__main__":
    unittest.main()
