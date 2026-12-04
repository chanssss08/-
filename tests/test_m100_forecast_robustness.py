import copy
import unittest
from unittest.mock import patch
from forecast_robustness import audit_forecast_robustness
from historical_model import forecast_history
from test_historical_model import TARGET, ASOF, CONFIG, history


class RobustnessTests(unittest.TestCase):
    def run_audit(self, rows=None, config=None):
        return audit_forecast_robustness(TARGET, history() if rows is None else rows,
            analysis_at_utc=ASOF, config=CONFIG if config is None else config)

    def test_known_prior_fraction_and_no_probability_reweighting(self):
        rows = history()
        original = copy.deepcopy(rows)
        result = self.run_audit(rows)
        self.assertEqual(result['baseline_probabilities'], forecast_history(TARGET, rows, analysis_at_utc=ASOF, config=CONFIG)['probabilities'])
        self.assertEqual(result['samples']['home']['league_prior_fraction_in_rate_formula'], .5)
        self.assertEqual(result['evaluated_variants'], 9)
        self.assertFalse(result['ranges_are_confidence_intervals'])
        self.assertFalse(result['strong_direction_authorized'])
        self.assertEqual(rows, original)

    def test_late_extreme_observation_cannot_affect_ranges(self):
        rows = history()
        rows.append({**rows[0], 'match_id': 'late', 'date': '2026-10-15',
                     'home_xg': 20, 'available_at_utc': '2026-10-22T00:00:00Z'})
        self.assertEqual(self.run_audit(rows)['probability_ranges'], self.run_audit()['probability_ranges'])

    def test_missing_or_duplicate_history_exposes_no_probabilities(self):
        for rows in ([], history()+[history()[0]]):
            result = self.run_audit(rows)
            self.assertEqual(result['status'], 'FORECAST_UNAVAILABLE')
            self.assertNotIn('baseline_probabilities', result)

    def test_old_rows_and_source_concentration_are_explicit(self):
        rows = history()
        for i, row in enumerate(rows):
            row['date'] = '2025-10-' + str(10+i)
        result = self.run_audit(rows)
        self.assertEqual(result['samples']['home']['older_than_180_days'], 2)
        self.assertIn('majority_selected_venue_history_older_than_90_days', result['warnings'])
        self.assertFalse(result['source_independence_authenticated'])

    def test_parameter_direction_flip_requires_review(self):
        from forecast_robustness import forecast_history as real
        def variant(*args, **kwargs):
            result = real(*args, **kwargs)
            if kwargs['config']['window'] == 20:
                result['probabilities'] = dict(H=.1, D=.2, A=.7)
            return result
        with patch('forecast_robustness.forecast_history', side_effect=variant):
            result = self.run_audit()
        self.assertEqual(result['parameter_stability'], 'UNSTABLE_REQUIRES_REVIEW')
        self.assertIn('top_outcome_changes_across_parameters', result['warnings'])

    def test_public_entry_does_not_revive_blocked_forecast(self):
        from m100_engine import analyze
        from test_m100_engine import envelope
        data = envelope()
        data['history'] = []
        result = analyze(data)
        self.assertEqual(result['forecast_robustness_audit']['status'], 'FORECAST_UNAVAILABLE')
        self.assertIsNone(result['research_forecast']['probabilities'])

    def test_public_entry_preserves_base_forecast(self):
        from m100_engine import analyze
        from test_m100_engine import envelope
        data = envelope()
        result = analyze(data)
        self.assertEqual(result['research_forecast']['probabilities'], result['forecast_robustness_audit']['baseline_probabilities'])
        self.assertFalse(result['production_ready'])
