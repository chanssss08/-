"""P3.0 goal-shape event decomposition; no betting model weight changes."""
import copy
import math
import unittest

from m100_goal_shape_risk import profile_goal_shape


def synthetic():
    m = [[0.0] * 6 for _ in range(6)]
    for (h, a), p in {
        (0, 0): .1, (3, 0): .2, (0, 3): .1,
        (2, 1): .2, (1, 2): .1, (5, 0): .05,
        (0, 5): .05, (1, 1): .2,
    }.items():
        m[h][a] = p
    return m


class TestGoalShape(unittest.TestCase):
    def test_full_over_and_btts_partition(self):
        d = profile_goal_shape(synthetic())
        e = d['events']
        self.assertAlmostEqual(e['over_2_5'], .7)
        self.assertAlmostEqual(e['both_teams_score_and_over_2_5'], .3)
        self.assertAlmostEqual(e['over_2_5_without_btts'], .4)
        self.assertAlmostEqual(e['btts_yes'], .5)
        self.assertAlmostEqual(e['one_sided_3plus'], .4)
        self.assertAlmostEqual(e['one_sided_5plus'], .1)
        self.assertAlmostEqual(e['over_3_5'], .1)
        self.assertAlmostEqual(e['over_4_5'], .1)
        self.assertAlmostEqual(e['total_6plus'], 0.)

    def test_high_score_may_be_btts_no(self):
        d = profile_goal_shape(synthetic())
        self.assertAlmostEqual(d['selected_unilateral_score_probabilities']['5-0'], .05)
        self.assertAlmostEqual(d['selected_unilateral_score_probabilities']['0-5'], .05)
        self.assertAlmostEqual(d['conditional_given_over_2_5']['btts_yes'], 3/7)
        self.assertAlmostEqual(d['conditional_given_over_2_5']['btts_no'], 4/7)

    def test_zero_goal_matrix_not_forced_to_btts_probability(self):
        m = [[0.] * 11 for _ in range(11)]
        m[0][0] = 1.
        d = profile_goal_shape(m)
        self.assertEqual(d['events']['btts_yes'], 0)
        self.assertEqual(d['events']['over_2_5'], 0)
        self.assertIsNone(d['conditional_given_over_2_5']['btts_yes'])
        self.assertIsNone(d['conditional_given_over_2_5']['btts_no'])

    def test_single_5_0_is_large_and_not_btts(self):
        m = [[0.] * 11 for _ in range(11)]
        m[5][0] = 1.
        d = profile_goal_shape(m)
        self.assertEqual(d['events']['over_2_5'], 1)
        self.assertEqual(d['events']['one_sided_5plus'], 1)
        self.assertEqual(d['events']['btts_yes'], 0)
        self.assertEqual(d['events']['home_wins_by_3plus'], 1)
        self.assertEqual(d['conditional_given_over_2_5']['btts_no'], 1)

    def test_one_to_one_is_btts_but_not_over(self):
        m = [[0.] * 5 for _ in range(5)]
        m[1][1] = 1.
        d = profile_goal_shape(m)
        self.assertEqual(d['events']['btts_yes'], 1)
        self.assertEqual(d['events']['over_2_5'], 0)
        self.assertEqual(d['events']['both_teams_score_and_over_2_5'], 0)

    def test_immutable_score_grid(self):
        m = synthetic()
        before = copy.deepcopy(m)
        profile_goal_shape(m)
        self.assertEqual(m, before)

    def test_invalid_mass_rejected(self):
        m = synthetic()
        m[0][0] += .1
        with self.assertRaisesRegex(ValueError, 'probability_mass_not_one'):
            profile_goal_shape(m)

    def test_negative_nonfinite_and_bool_rejected(self):
        for bad in (-.01, float('nan'), float('inf'), True):
            with self.subTest(bad=bad):
                m = synthetic()
                m[0][0] = bad
                with self.assertRaisesRegex(ValueError, 'invalid_score_probability'):
                    profile_goal_shape(m)

    def test_nonrectangular_rejected(self):
        for mat in ([], [[1.], [0., 0.]], [[1.], []], 'foo'):
            with self.subTest(mat=mat):
                with self.assertRaisesRegex(ValueError, 'invalid_score_grid'):
                    profile_goal_shape(mat)

    def test_betting_and_calibration_blocked(self):
        d = profile_goal_shape(synthetic())
        self.assertFalse(d['additional_weight_applied'])
        self.assertFalse(d['independent_prospective_calibration_passed'])
        self.assertFalse(d['betting_direction_authorized'])
        self.assertFalse(d['production_ready'])
        self.assertTrue(d['disjoint_partition_checked'])


if __name__ == '__main__':
    unittest.main()
