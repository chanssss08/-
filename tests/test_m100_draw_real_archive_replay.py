"""M100 P0.2 real-archive draw replay: retrospective, not forward live validation."""
from __future__ import annotations
import copy
import unittest

from scripts.m100_archive_challenger_benchmark import evaluate_archive
from scripts.m100_draw_real_archive_replay import analyze_draw_replay, _verify_replay_case
from test_m100_archive_challenger_benchmark import synthetic

KW = {
    "history_start": "2022-01-01",
    "calibration_start": "2022-03-15",
    "evaluation_start": "2022-06-20",
    "evaluation_end": "2022-10-28",
    "max_evaluated": 500,
}


class DrawRealArchiveReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = synthetic(300)
        cls.report = analyze_draw_replay(cls.rows, **KW)

    def test_same_real_archive_fixture_identity_for_all_markets(self):
        report = self.report
        self.assertEqual(report["status"], "RETROSPECTIVE_DRAW_FULL_MARKET_REPLAY_NOT_LIVE_VALIDATION")
        self.assertGreaterEqual(report["calibration"]["fit_cases"], 60)
        self.assertGreaterEqual(report["calibration"]["evaluation_cases"], 60)
        self.assertEqual(report["scored_evaluation_matches"], report["calibration"]["evaluation_cases"])
        cards = report["multimarket_scorecards"]
        self.assertEqual(cards["baseline"]["matches"], cards["draw_challenger"]["matches"])
        self.assertEqual(cards["baseline"]["fixture_identity_sha256"],
                         cards["draw_challenger"]["fixture_identity_sha256"])
        self.assertTrue(report["paired_multimarket_comparison"]["fixture_identity_matched"])
        self.assertTrue(report["paired_multimarket_comparison"]["asian_proper_scores_included"])
        self.assertEqual(len(report["paired_multimarket_comparison"]["candidate_minus_reference"]), 8)
        self.assertFalse(report["model_promoted"])
        self.assertFalse(report["production_ready"])
        self.assertFalse(report["calibration"]["untouched_forward_holdout_verified"])

    def test_archive_capture_is_explicit_and_not_an_immutable_freeze(self):
        rows = self.rows
        basic = evaluate_archive(rows,
            history_start=KW["history_start"], evaluation_start=KW["calibration_start"],
            evaluation_end=KW["evaluation_end"], max_evaluated=KW["max_evaluated"],
            variants=("baseline",))
        captured = evaluate_archive(rows,
            history_start=KW["history_start"], evaluation_start=KW["calibration_start"],
            evaluation_end=KW["evaluation_end"], max_evaluated=KW["max_evaluated"],
            variants=("baseline",), capture_draw_replay_rows=True)
        self.assertNotIn("draw_replay_rows", basic)
        self.assertEqual(captured["comparisons"], basic["comparisons"])
        self.assertEqual(captured["evaluated_fixture_id_sha256"],
                         basic["evaluated_fixture_id_sha256"])
        self.assertEqual(captured["draw_replay_information_cutoff"], "PRIOR_CALENDAR_DATES_ONLY")
        self.assertFalse(captured["draw_replay_has_authenticated_original_prematch_availability"])
        first = captured["draw_replay_rows"][0]
        self.assertIn("model", first)
        self.assertIn("home_mean", first)
        self.assertEqual(first["actual"], "H" if first["home_goals"] > first["away_goals"] else
                         "A" if first["home_goals"] < first["away_goals"] else "D")

    def test_unadjusted_matrices_can_be_reconstructed_without_result(self):
        captured = evaluate_archive(self.rows, history_start=KW["history_start"],
            evaluation_start=KW["calibration_start"], evaluation_end=KW["evaluation_end"],
            max_evaluated=KW["max_evaluated"], variants=("baseline",),
            capture_draw_replay_rows=True)
        fixture = captured["draw_replay_rows"][-1]
        self.assertAlmostEqual(sum(map(sum, _verify_replay_case(
            fixture, "england_premier_league"))), 1)
        wrong = copy.deepcopy(fixture)
        wrong["actual"] = "H" if fixture["actual"] != "H" else "A"
        with self.assertRaisesRegex(ValueError, "actual_disagrees"):
            _verify_replay_case(wrong, "england_premier_league")
        wrong = copy.deepcopy(fixture)
        wrong["model"]["D"] += .1
        with self.assertRaisesRegex(ValueError, "not_from_original"):
            _verify_replay_case(wrong, "england_premier_league")

    def test_cap_and_mixed_leagues_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "cap_hit"):
            analyze_draw_replay(self.rows, **{**KW, "max_evaluated": 120})
        with self.assertRaises(ValueError):
            analyze_draw_replay(self.rows, **{**KW, "calibration_start": KW["evaluation_start"]})
        broken = copy.deepcopy(self.rows)
        broken[10]["home_goals"] = 2.2
        with self.assertRaises(ValueError):
            analyze_draw_replay(broken, **KW)

    def test_existing_capture_contract_does_not_accept_implicit_draw_replay(self):
        with self.assertRaisesRegex(ValueError, "invalid_draw_replay_capture_flag"):
            evaluate_archive(self.rows, history_start=KW["history_start"],
                evaluation_start=KW["calibration_start"], evaluation_end=KW["evaluation_end"],
                variants=("baseline",), capture_draw_replay_rows=1)
        with self.assertRaisesRegex(ValueError, "unmodified_baseline"):
            evaluate_archive(self.rows, history_start=KW["history_start"],
                evaluation_start=KW["calibration_start"], evaluation_end=KW["evaluation_end"],
                variants=("baseline", "pooled"), capture_draw_replay_rows=True)


if __name__ == "__main__":
    unittest.main()
