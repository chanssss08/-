"""P2.9 strict original source + exact-case five-market acceptance tests."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.m100_p22_three_model_full_archive_replay import evaluate_same_fixture
from scripts.m100_p23_reliability_tail_audit import CANDIDATES, PERIODS
from scripts.m100_p25_temporal_challenger_gate import LEAGUES
from scripts.m100_p29_full_archive_joint_replay import (
    verify_p29_full_joint_source_replay, main,
)
from scripts.m100_p29_joint_score_matrix import MARKET_FIELDS


N_PERIOD = {"2024_25": 200, "2025_26": 200, "2026_27_partial": 100}


def report_stub():
    matched = 500
    checksum = "a" * 64
    baseline = {field: .35 for field in MARKET_FIELDS}
    scores = {v: dict(baseline) for v in CANDIDATES}
    shadow = {"status": "P29_COHERENT_JOINT_SCORE_MATRIX_RESEARCH_ONLY",
              "fixtures": matched, "source_p28_original_case_sha256": checksum,
              "source_1x2_goal_bucket_btts_and_asian_derived_from_same_matrix": True,
              "calibration_offsets_frozen_only_on_2024_25_historical_outcomes": True,
              "pre_match_rates_reconstructed_only_from_prior_history": True,
              "shadow_competition_cohorts_identical": True,
              "asian_prices_or_value_not_evaluated": True,
              "source_upstream_prematch_publication_authenticated": False,
              "independent_forward_accuracy_verified": False,
              "retrained_or_deployed_live_model": False,
              "production_ready": False, "selection_recommendation": "NO_CALL",
              "five_market_families": ["1x2", "exact_score", "goal_totals",
                                       "both_teams_score", "asian_handicap"],
              "candidate_results": {}}
    p28 = {"candidate_results": {}}
    p25 = {"same_fixture_ids_sha256": checksum, "by_period": {}}
    for period, count in N_PERIOD.items():
        p25["by_period"][period] = {
            "by_league": {
                league: {"fixtures": count // 5} for league in LEAGUES}}
    for variant in CANDIDATES:
        by_period = {}
        frozen_by_period = {}
        for period, count in N_PERIOD.items():
            league = {l: {"fixtures": count // 5} for l in LEAGUES}
            by_period[period] = {
                "fixtures": count, "by_league": league,
                "markets": {"original": dict(baseline),
                            "shadow": dict(baseline)},
            }
            frozen_by_period[period] = {
                "original": {"metrics": {
                    "1x2_log_loss": .35, "1x2_brier": .35}},
                "shadow": {"metrics": {
                    "1x2_log_loss": .35, "1x2_brier": .35}}}
        shadow["candidate_results"][variant] = {
            "live_parameters_unchanged": True,
            "by_period": by_period,
            "pooled_descriptive_scores": {
                "fixtures": matched, "markets": {
                    "original": dict(baseline), "shadow": dict(baseline)}}}
        p28["candidate_results"][variant] = {"periods": frozen_by_period}
    return {
        "p29_joint_score_matrix": shadow,
        "p25_chronological_challenger_gate": p25,
        "p28_shadow_calibration": p28,
        "pooled_proper_scores_and_direction_accuracy": scores,
    }


class P29FullSourceReconciliationTests(unittest.TestCase):
    def checked(self, report):
        with patch(
                "scripts.m100_p29_full_archive_joint_replay.verify_p28_source_coherent_shadow",
                return_value={"source": "P27_VERIFIED_ONLY_MOCK",
                              "full_original_source_bodies": 45,
                              "fully_reconciled_original_rows": 14635}
        ), patch("scripts.m100_p29_full_archive_joint_replay.EXPECTED_MATCHED_FIXTURES",
                 500), patch("scripts.m100_p29_full_archive_joint_replay.EXPECTED_PERIODS",
                             N_PERIOD):
            return verify_p29_full_joint_source_replay(
                report, {}, fingerprint={"sha": "0"*40, "size": 0})

    def test_full_synthetic_original_scorecard_reconciles_under_explicit_mock(self):
        r = report_stub()
        result = self.checked(r)
        self.assertEqual(result["status"],
                         "P29_ORIGINAL_SOURCE_VERIFIED_FIVE_MARKETS_JOINT_RESEARCH_ONLY")
        self.assertEqual(result["same_fixture_original_challenger_cases"], 500)
        self.assertTrue(result["original_p22_all_five_market_families_reconciled"])
        self.assertFalse(result["official_live_probabilities_changed"])
        self.assertFalse(result["production_ready"])

    def test_real_p28_and_p27_source_gate_cannot_be_skipped(self):
        with self.assertRaises((KeyError, ValueError)):
            verify_p29_full_joint_source_replay(
                report_stub(), {}, fingerprint={"sha": "0"*40, "size": 0})

    def test_missing_one_candidate_fails(self):
        r = report_stub()
        del r["p29_joint_score_matrix"]["candidate_results"]["baseline"]
        with self.assertRaisesRegex(ValueError, "incomplete_or_promoted"):
            self.checked(r)

    def test_one_asian_original_brier_drift_fails(self):
        r = report_stub()
        r["p29_joint_score_matrix"]["candidate_results"]["goals_only"][
            "pooled_descriptive_scores"]["markets"]["original"][
                "asian_home_plus_1_brier"] += .01
        with self.assertRaisesRegex(ValueError, "full_market_score_drift"):
            self.checked(r)

    def test_original_three_period_cohort_required(self):
        r = report_stub()
        r["p29_joint_score_matrix"]["candidate_results"]["baseline"][
            "by_period"]["2026_27_partial"]["fixtures"] = 90
        with self.assertRaisesRegex(ValueError, "temporal_cohort_changed"):
            self.checked(r)

    def test_original_one_league_case_count_must_not_change(self):
        r = report_stub()
        r["p29_joint_score_matrix"]["candidate_results"]["baseline"][
            "by_period"]["2025_26"]["by_league"][LEAGUES[0]]["fixtures"] -= 1
        with self.assertRaisesRegex(ValueError, "original_league_pairing"):
            self.checked(r)

    def test_p28_shadow_1x2_must_match_matrix_projection(self):
        r = report_stub()
        r["p29_joint_score_matrix"]["candidate_results"]["baseline"][
            "by_period"]["2025_26"]["markets"]["shadow"]["log_loss"] += .01
        with self.assertRaisesRegex(ValueError, "unpaired_calibration"):
            self.checked(r)

    def test_1x2_and_goal_source_coherence_flag_cannot_be_false(self):
        r = report_stub()
        r["p29_joint_score_matrix"][
            "source_1x2_goal_bucket_btts_and_asian_derived_from_same_matrix"] = False
        with self.assertRaisesRegex(ValueError, "incomplete_or_promoted"):
            self.checked(r)

    def test_production_promotion_claim_rejected(self):
        r = report_stub()
        r["p29_joint_score_matrix"]["retrained_or_deployed_live_model"] = True
        with self.assertRaisesRegex(ValueError, "incomplete_or_promoted"):
            self.checked(r)

    def test_model_prior_gate_requires_complete_original_replay(self):
        with self.assertRaisesRegex(ValueError, "p29_requires_p28"):
            evaluate_same_fixture([], include_p29_joint_matrix=True)

    def test_missing_archive_returns_blocked_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "blocked.json"
            self.assertEqual(main(["--data-root", tmp, "--output", str(out)]), 1)
            r = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(r["status"],
                             "P29_ORIGINAL_SOURCE_OR_JOINT_MARKET_REPLAY_BLOCKED")
            self.assertFalse(r["production_ready"])
            self.assertEqual(r["selection_recommendation"], "NO_CALL")

    def test_previous_audit_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "immutable.json"
            out.write_text("unchanged", encoding="utf-8")
            self.assertEqual(main(["--output", str(out)]), 2)
            self.assertEqual(out.read_text(encoding="utf-8"), "unchanged")


if __name__ == "__main__":
    unittest.main()
