"""Regression for mandatory five-league, identity-matched, fail-closed census."""
import copy
import unittest

from m100_multimarket_score_audit import PROPER_SCORE_FIELDS, OPTIONAL_ASIAN_PROPER_FIELDS
from scripts.m100_draw_multileague_replay import (
    LEAGUES, aggregate_five_leagues, NONPROMOTION_STATUS,
)
from scripts.m100_draw_calibration_challenger import OFFSETS


def fake_report(league, i, *, candidate_log_loss=.99):
    fields = PROPER_SCORE_FIELDS + OPTIONAL_ASIAN_PROPER_FIELDS
    sig = format(i + 1, "064x")
    orig = {key: .3 for key in fields}
    candidate = {key: .29 for key in fields}
    p = dict(cases=100, log_loss=1.0, multiclass_brier=.64,
             draw_binary_brier=.20, top_choice_accuracy=.48,
             mean_draw_probability=.23, actual_draw_fraction=.25,
             actual_draw_count=25, selected_draw_count=0, correct_draw_count=0)
    q = {**p, "log_loss": candidate_log_loss, "multiclass_brier": .63,
         "draw_binary_brier": .19, "top_choice_accuracy": .49,
         "mean_draw_probability": .24}
    return {
        "league": league,
        "status": "RETROSPECTIVE_DRAW_FULL_MARKET_REPLAY_NOT_LIVE_VALIDATION",
        "history_start": "2022-08-01", "calibration_start": "2024-08-01",
        "evaluation_start": "2025-08-01", "evaluation_end": "2026-07-31",
        "production_ready": False, "model_promoted": False,
        "model_weights_modified": False, "full_frozen_forward_validation": False,
        "source_publication_clocks_independently_verified": False,
        "scored_evaluation_matches": 100,
        "archive_candidate_generation": {
            "status": "DATE_ORDERED_ARCHIVE_CHALLENGER_DIAGNOSTIC_NOT_FORWARD_VALIDATION"
        },
        "calibration": {"status": "CHRONOLOGICAL_DRAW_RESEARCH_CHALLENGER_ONLY",
                        "competition": league, "model_promoted": False,
                        "production_ready": False, "fit_cases": 100,
                        "evaluation_cases": 100, "selected_log_odds_shift": .2,
                        "evaluation_baseline": p, "evaluation_challenger": q},
        "multimarket_scorecards": {
            "baseline": {"matches": 100, "fixture_identity_sha256": sig, **orig},
            "draw_challenger": {"matches": 100, "fixture_identity_sha256": sig, **candidate}
        },
        "paired_multimarket_comparison": {
            "fixture_identity_matched": True, "asian_proper_scores_included": True,
            "paired_fixture_count": 100, "fixture_identity_sha256": sig,
            "production_promotion_authorized": False,
            "candidate_minus_reference": {key: -.01 for key in fields},
            "improved_proper_scores": list(fields), "worsened_proper_scores": []
        }
    }


def five():
    return [fake_report(league, i) for i, league in enumerate(LEAGUES)]


class FixedDrawGridTests(unittest.TestCase):
    def test_predeclared_grid_is_symmetric_dense_and_neutral(self):
        self.assertEqual(OFFSETS[0], -.8)
        self.assertEqual(OFFSETS[-1], .8)
        self.assertEqual(len(OFFSETS), 17)
        self.assertEqual(OFFSETS[8], 0)
        self.assertEqual(len(set(OFFSETS)), 17)


class FiveLeagueReportTests(unittest.TestCase):
    def test_complete_pairing_aggregation_and_no_promotion(self):
        rows=five()
        old=copy.deepcopy(rows)
        report=aggregate_five_leagues(rows)
        self.assertEqual(report["status"], NONPROMOTION_STATUS)
        self.assertEqual(report["scored_evaluation_matches_total"], 500)
        self.assertEqual(report["fit_cases_total"], 500)
        self.assertEqual(len(report["leagues"]), 5)
        self.assertEqual(report["weighted_1x2_delta"]["log_loss"], -.01)
        self.assertEqual(report["weighted_multimarket_delta"]["over_2_5_brier"], -.01)
        self.assertFalse(report["production_ready"])
        self.assertFalse(report["model_promoted"])
        self.assertTrue(report["all_leagues_and_markets_research_nonworsening"])
        self.assertEqual(rows,old)
        self.assertEqual(report, aggregate_five_leagues(list(reversed(rows))))

    def test_no_cherry_pick_favorable_leagues(self):
        with self.assertRaisesRegex(ValueError, "all_five_leagues"):
            aggregate_five_leagues(five()[:-1])
        same=five()
        same[-1]=copy.deepcopy(same[-2])
        with self.assertRaisesRegex(ValueError, "all_five_leagues"):
            aggregate_five_leagues(same)

    def test_one_league_deterioration_disables_all_leagues_criterion(self):
        rows=five()
        rows[3]["calibration"]["evaluation_challenger"]["log_loss"]=1.04
        report=aggregate_five_leagues(rows)
        self.assertTrue(report["any_league_log_loss_worsened"])
        self.assertFalse(report["all_leagues_and_markets_research_nonworsening"])

    def test_one_market_deterioration_is_not_concealed(self):
        rows=five()
        for r in rows:
            r["multimarket_scorecards"]["draw_challenger"]["btts_brier"] = .34
            r["paired_multimarket_comparison"]["candidate_minus_reference"]["btts_brier"] = .04
            r["paired_multimarket_comparison"]["worsened_proper_scores"] = ["btts_brier"]
            r["paired_multimarket_comparison"]["improved_proper_scores"].remove("btts_brier")
        report=aggregate_five_leagues(rows)
        self.assertTrue(report["any_multimarket_proper_score_worsened"])
        self.assertGreater(report["weighted_multimarket_delta"]["btts_brier"],0)
        self.assertFalse(report["all_leagues_and_markets_research_nonworsening"])

    def test_mismatched_fingerprint_or_scored_denominator_rejected(self):
        rows=five()
        rows[2]["multimarket_scorecards"]["draw_challenger"]["fixture_identity_sha256"]="f"*64
        with self.assertRaisesRegex(ValueError, "identity_hash"):
            aggregate_five_leagues(rows)
        rows=five()
        rows[2]["calibration"]["evaluation_challenger"]["cases"]=99
        with self.assertRaisesRegex(ValueError, "evaluation_fixture_denominator"):
            aggregate_five_leagues(rows)

    def test_stale_comparison_deltas_are_rejected(self):
        rows=five()
        rows[0]["paired_multimarket_comparison"]["candidate_minus_reference"]["scoreline_log_loss"] = 0
        with self.assertRaisesRegex(ValueError, "stale_or_inconsistent_league"):
            aggregate_five_leagues(rows)

    def test_period_source_and_market_partiality_block(self):
        rows=five()
        rows[1]["evaluation_end"]="2026-06-01"
        with self.assertRaisesRegex(ValueError,"mismatched_league_dates"):
            aggregate_five_leagues(rows)
        rows=five()
        rows[1]["source_publication_clocks_independently_verified"]=True
        with self.assertRaisesRegex(ValueError,"unpromoted_research"):
            aggregate_five_leagues(rows)
        rows=five()
        del rows[1]["multimarket_scorecards"]["baseline"]["asian_home_minus_1_brier"]
        with self.assertRaisesRegex(ValueError, "incomplete_multimarket"):
            aggregate_five_leagues(rows)


if __name__ == "__main__":
    unittest.main()
