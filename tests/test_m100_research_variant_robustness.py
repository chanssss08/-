"""Regression: research sensitivity grid never silently switches model variant."""
import unittest

from forecast_robustness import audit_forecast_robustness
from historical_model import forecast_history
from m100_engine import analyze
from test_historical_model import TARGET, ASOF, CONFIG, history
from test_m100_engine import envelope


class VariantRobustnessConsistencyTests(unittest.TestCase):
    def test_all_research_variants_keep_same_model_in_sensitivity_grid(self):
        for research_variant in ('baseline', 'pooled', 'time_decay_pooled', 'goals_96'):
            with self.subTest(research_variant=research_variant):
                rows = history()
                cfg = {**CONFIG, 'research_variant': research_variant}
                audit = audit_forecast_robustness(
                    TARGET, rows, analysis_at_utc=ASOF, config=cfg)
                forecast = forecast_history(
                    TARGET, rows, analysis_at_utc=ASOF, config=cfg)
                self.assertEqual(audit['status'], 'RESEARCH_PARAMETER_SENSITIVITY')
                self.assertEqual(audit['research_variant'], research_variant)
                self.assertTrue(audit['candidate_variant_preserved_in_grid'])
                self.assertEqual(audit['baseline_probabilities'], forecast['probabilities'])
                grid_cfg = {**cfg, 'window': 5, 'shrinkage': 4.0}
                expected_grid = forecast_history(
                    TARGET, rows, analysis_at_utc=ASOF, config=grid_cfg)
                matching = [row for row in audit['variants']
                            if row['window'] == 5 and row['shrinkage'] == 4.0]
                self.assertEqual(len(matching), 1)
                self.assertEqual(matching[0]['research_variant'], research_variant)
                self.assertEqual(matching[0]['probabilities'],
                                 expected_grid['probabilities'])
                self.assertEqual(audit['time_decay_applied'],
                                 research_variant == 'time_decay_pooled')
                self.assertEqual(audit['goal_mean_calibration_applied'],
                                 research_variant == 'goals_96')
                self.assertEqual(audit['samples']['home']['venue_shrinkage_fraction_applicable'],
                                 research_variant in ('baseline', 'goals_96'))

    def test_public_engine_never_reports_baseline_grid_as_challenger(self):
        for research_variant in ('pooled', 'time_decay_pooled', 'goals_96'):
            with self.subTest(research_variant=research_variant):
                env = envelope()
                env['history_config'] = {**CONFIG, 'research_variant': research_variant}
                result = analyze(env)
                self.assertEqual(result['status'], 'RESEARCH_ANALYZED')
                audit = result['forecast_robustness_audit']
                self.assertEqual(audit['research_variant'], research_variant)
                self.assertEqual(audit['baseline_probabilities'],
                                 result['research_forecast']['probabilities'])
                grid_cfg = {**CONFIG, 'window': 5, 'shrinkage': 4.0,
                            'research_variant': research_variant}
                expected_grid = forecast_history(
                    env['target'], env['history'],
                    analysis_at_utc=env['analysis_at_utc'], config=grid_cfg)
                matching = [row for row in audit['variants']
                            if row['window'] == 5 and row['shrinkage'] == 4.0]
                self.assertEqual(len(matching), 1)
                self.assertEqual(matching[0]['probabilities'],
                                 expected_grid['probabilities'])
                self.assertFalse(result['production_ready'])
                self.assertEqual(result['direction'], 'NO_CALL')


if __name__ == '__main__':
    unittest.main()
