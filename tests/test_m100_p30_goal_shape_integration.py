"""M100 P3.0 integration: goal-shape diagnostics are derived, not model-trained."""
from __future__ import annotations

import copy
import unittest

from m100_engine import analyze
from test_m100_engine import envelope


class GoalShapeM100IntegrationTests(unittest.TestCase):
    def test_same_original_research_matrix_reconciles_over25(self):
        report = analyze(envelope())
        self.assertEqual(report['status'], 'RESEARCH_ANALYZED')
        shape = report['goal_shape_risk_audit']
        self.assertEqual(shape['status'], 'ASSESSED_GOAL_SHAPE_RESEARCH_ONLY')
        self.assertEqual(shape['selection_recommendation'], 'NO_CALL')
        self.assertFalse(shape['additional_weight_applied'])
        self.assertFalse(shape['betting_direction_authorized'])
        self.assertFalse(shape['production_ready'])
        self.assertAlmostEqual(
            shape['events']['over_2_5'],
            report['goal_distribution_audit']['half_goal_line_probabilities']['2.5']['over'],
            places=7)
        self.assertAlmostEqual(
            shape['events']['over_2_5'],
            shape['over_2_5_partition']['both_teams_score']
            + shape['over_2_5_partition']['only_one_team_scores'],
            places=8)

    def test_different_market_prices_cannot_move_unilateral_goal_risk(self):
        data = envelope()
        prior = copy.deepcopy(data)
        baseline = analyze(data)
        for quote in data['market_quotes']['1x2']:
            quote.update(home=1.1, draw=9, away=22)
        after = analyze(data)
        self.assertEqual(baseline['goal_shape_risk_audit'],
                         after['goal_shape_risk_audit'])
        self.assertEqual(baseline['research_forecast'],
                         after['research_forecast'])
        self.assertEqual(prior['history'], data['history'])
        self.assertEqual(after['direction'], 'NO_CALL')
        self.assertFalse(after['production_ready'])

    def test_selected_dixon_coles_score_grid_is_used(self):
        data = envelope()
        data['history_config'] = {
            **data['history_config'],
            'research_variant': 'time_decay_pooled_dc'}
        report = analyze(data)
        self.assertEqual(report['status'], 'RESEARCH_ANALYZED')
        shape = report['goal_shape_risk_audit']
        self.assertEqual(shape['selected_research_variant'], 'time_decay_pooled_dc')
        self.assertAlmostEqual(
            shape['events']['over_2_5'],
            report['goal_distribution_audit']['half_goal_line_probabilities']['2.5']['over'],
            places=7)

    def test_missing_history_and_xg_exposes_no_goal_shape(self):
        report = analyze({'target': {}, 'history': []})
        self.assertEqual(report['goal_shape_risk_audit']['status'],
                         'NOT_AVAILABLE_RESEARCH_BLOCKED')
        self.assertIsNone(report['goal_shape_risk_audit']['probabilities'])
        self.assertNotIn('events', report['goal_shape_risk_audit'])
        self.assertFalse(report['goal_shape_risk_audit']['production_ready'])

    def test_mismatched_screenshot_cannot_leak_goal_shape(self):
        data = envelope()
        data['screenshot_match_card'] = {
            'match_code': '周六006', 'competition': 'League',
            'home_team': 'Home', 'away_team': 'Away', 'screenshot_odds': 1.3}
        report = analyze(data)
        self.assertEqual(report['status'], 'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY')
        self.assertEqual(report['goal_shape_risk_audit']['status'],
                         'NOT_AVAILABLE_RESEARCH_BLOCKED')
        self.assertNotIn('events', report['goal_shape_risk_audit'])


if __name__ == '__main__':
    unittest.main()
