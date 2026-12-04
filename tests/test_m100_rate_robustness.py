"""P2.4 xG rate-stress software regressions; no prospective claims."""
import copy
import math
import unittest

from m100_rate_robustness import audit_rate_robustness, SCENARIOS
from m100_score_dependence import research_score_matrix, VARIANT
from m100_engine import analyze
from test_m100_engine import envelope


class RateRobustnessResearchTests(unittest.TestCase):
    def test_baseline_comes_from_existing_unmodified_matrix(self):
        h, a = 1.8, 1.2
        out = audit_rate_robustness(h, a)
        matrix = research_score_matrix(h, a)
        p_home = sum(p for i, row in enumerate(matrix) for j, p in enumerate(row) if i > j)
        p_draw = sum(p for i, row in enumerate(matrix) for j, p in enumerate(row) if i == j)
        p_away = sum(p for i, row in enumerate(matrix) for j, p in enumerate(row) if i < j)
        self.assertAlmostEqual(out["scenarios"]["baseline"]["1x2"]["H"], p_home, places=7)
        self.assertAlmostEqual(out["scenarios"]["baseline"]["1x2"]["D"], p_draw, places=7)
        self.assertAlmostEqual(out["scenarios"]["baseline"]["1x2"]["A"], p_away, places=7)
        self.assertFalse(out["improved_prospective_accuracy_proven"])
        self.assertTrue(out["underlying_forecast_unchanged"])

    def test_close_match_fragile_win_direction_and_ou(self):
        out = audit_rate_robustness(1.3, 1.3)
        self.assertTrue(out["fragility"]["1x2_top_direction_changes"])
        self.assertTrue(out["fragility"]["over_2_5_crosses_50_percent"])
        self.assertEqual(set(out["scenarios"]), set(SCENARIOS))

    def test_zero_rates_have_no_phantom_events(self):
        for variant in ("baseline", VARIANT):
            with self.subTest(variant=variant):
                out = audit_rate_robustness(0, 0, research_variant=variant)
                for event in out["scenarios"].values():
                    self.assertEqual(event["top_1x2"], "D")
                    self.assertEqual(event["total_4plus"], 0.0)
                    self.assertEqual(event["total_6plus"], 0.0)
                    self.assertEqual(event["1x2"]["D"], 1.0)

    def test_all_scenarios_have_probability_mass_and_nested_tails(self):
        for means in ((1.8, 1.2), (2.5, .5), (.3, 2.3)):
            out = audit_rate_robustness(*means)
            for v in out["scenarios"].values():
                self.assertAlmostEqual(sum(v["1x2"].values()), 1, places=6)
                self.assertGreaterEqual(v["over_2_5"], v["over_3_5"])
                self.assertGreaterEqual(v["total_4plus"], v["total_6plus"])
                self.assertEqual(v["total_4plus"], v["over_3_5"])

    def test_dc_variant_uses_same_selected_score_matrix_family(self):
        normal = audit_rate_robustness(1.3, 1.2)
        dc = audit_rate_robustness(1.3, 1.2, research_variant=VARIANT)
        self.assertEqual(dc["score_matrix_family"], "dixon_coles")
        self.assertNotEqual(normal["scenarios"]["baseline"]["1x2"]["D"],
                            dc["scenarios"]["baseline"]["1x2"]["D"])
        self.assertEqual(dc["selected_model_variant"], VARIANT)

    def test_reject_missing_invalid_and_out_of_domain_without_clipping(self):
        for bad in (None, True, float("nan"), float("inf"), -1, 8.1):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                audit_rate_robustness(bad, 1)
        edge = audit_rate_robustness(8, 1)
        self.assertEqual(edge["status"], "BLOCKED_STRESS_OUTSIDE_BASE_MODEL_DOMAIN")
        self.assertNotIn("scenarios", edge)
        self.assertFalse(edge["production_ready"])

    def test_engine_diagnostic_does_not_change_probabilities(self):
        raw = envelope()
        original = copy.deepcopy(raw)
        report = analyze(raw)
        self.assertEqual(raw, original)
        self.assertEqual(report["status"], "RESEARCH_ANALYZED")
        self.assertEqual(report["rate_robustness_audit"]["status"],
                         "UNFITTED_RATE_ROBUSTNESS_RESEARCH_ONLY")
        self.assertFalse(report["rate_robustness_audit"]["production_ready"])
        self.assertEqual(report["direction"], "NO_CALL")
        self.assertFalse(report["production_ready"])
        again = analyze(original)
        self.assertEqual(report["research_forecast"], again["research_forecast"])

    def test_engine_market_odds_cannot_modify_stress_or_xg(self):
        first = analyze(envelope())
        row = envelope()
        for quote in row["market_quotes"]["1x2"]:
            quote.update(home=1.05, draw=15, away=30)
        second = analyze(row)
        self.assertEqual(first["research_forecast"], second["research_forecast"])
        self.assertEqual(first["rate_robustness_audit"], second["rate_robustness_audit"])

    def test_blocked_model_does_not_leak_research_scenarios(self):
        blocked = analyze({"target": {}, "history": []})
        self.assertEqual(blocked["rate_robustness_audit"]["status"],
                         "NOT_AVAILABLE_RESEARCH_BLOCKED")
        self.assertNotIn("scenarios", blocked["rate_robustness_audit"])
        self.assertEqual(blocked["direction"], "NO_CALL")

    def test_health_exposes_status_without_accuracy_claim(self):
        import engine
        health = engine.health()
        p24 = health["research_rate_robustness"]
        self.assertEqual(p24["fixed_relative_goal_mean_stress"], .15)
        self.assertFalse(p24["prospective_accuracy_verified"])
        self.assertFalse(p24["model_weights_modified"])
        self.assertFalse(health["production_ready"])

    def test_bad_screenshot_stays_blocked_and_has_no_stress_scenarios(self):
        row = envelope()
        row["screenshot_match_card"] = {"home_team": "a", "away_team": "b",
                                         "competition": "league", "screenshot_odds": 1.3}
        blocked = analyze(row)
        self.assertEqual(blocked["status"], "BLOCKED_SCREENSHOT_FIXTURE_IDENTITY")
        self.assertNotIn("scenarios", blocked["rate_robustness_audit"])


if __name__ == "__main__":
    unittest.main()
