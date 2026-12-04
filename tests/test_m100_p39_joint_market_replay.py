"""P3.9 synthetic same-grid scoring tests; 4 Brazil results are validation vectors only."""
import random
import unittest

from scripts.m100_p39_joint_market_replay import grade_joint_matrix, settle_asian


def point(h, a, n=6):
    grid = [[0.0] * n for _ in range(n)]
    grid[h][a] = 1.0
    return grid


class P39JointReplayTests(unittest.TestCase):
    def test_perfect_home_win_and_over_btts(self):
        result = grade_joint_matrix(point(2, 1), 2, 1,
                                    asian_lines=(("H", -.5), ("H", -1.5)))
        self.assertAlmostEqual(result["one_x_two_brier"], 0)
        self.assertAlmostEqual(result["events_brier"]["btts_yes"], 0)
        self.assertEqual([x["settlement"] for x in result["asian"]], ["win", "loss"])
        self.assertTrue(result["actual"]["over_2_5"])
        self.assertFalse(result["production_ready"])

    def test_002_home_minus_one_seventyfive_loses_one_goal_win(self):
        self.assertEqual(settle_asian(2, 1, side="H", line=-1.75), "loss")
        self.assertEqual(settle_asian(2, 0, side="H", line=-1.75), "half_win")
        self.assertEqual(settle_asian(1, 0, side="H", line=-1.25), "half_loss")

    def test_001_away_minus_quarter_wins(self):
        self.assertEqual(settle_asian(0, 1, side="A", line=-.25), "win")
        self.assertEqual(settle_asian(1, 1, side="A", line=-.25), "half_loss")

    def test_004_home_draw_no_bet_push_quarter_half_loss(self):
        self.assertEqual(settle_asian(0, 0, side="H", line=0), "push")
        self.assertEqual(settle_asian(0, 0, side="H", line=-.25), "half_loss")
        self.assertEqual(settle_asian(0, 0, side="A", line=.25), "half_win")

    def test_003_four_nil_unilateral_tail_independent_of_btts(self):
        grade = grade_joint_matrix(point(4, 0), 4, 0)
        self.assertEqual(grade["probabilities"]["one_sided_3plus"], 1.)
        self.assertEqual(grade["probabilities"]["btts_yes"], 0.)
        self.assertEqual(grade["probabilities"]["total_4plus"], 1.)
        self.assertEqual(grade["events_brier"]["one_sided_3plus"], 0.)

    def test_004_zero_nil_not_automatically_zero_goal_forecast(self):
        grade = grade_joint_matrix([[.25, .25], [.25, .25]], 0, 0)
        self.assertEqual(grade["probabilities"]["zero_zero"], .25)
        self.assertAlmostEqual(grade["events_brier"]["zero_zero"], .5625)

    def test_missing_or_invalid_grid_rejected(self):
        for grid in (None, [], [[.1]], [[float("nan"), .5], [.25, .25]],
                     [[True, 0], [0, 0]], [[.5], [.5, 0]]):
            with self.subTest(grid=str(grid)):
                with self.assertRaises(ValueError):
                    grade_joint_matrix(grid, 0, 0)

    def test_invalid_line_or_goals_fail_closed(self):
        for value in (float("nan"), True, "-.3", 11, "bogus"):
            with self.subTest(value=str(value)):
                with self.assertRaises(ValueError):
                    settle_asian(1, 0, side="H", line=value)
        with self.assertRaises(ValueError):
            grade_joint_matrix(point(0, 0), True, 0)
        for bad in (None, ((("H", -.5),),), (("H", -.5), ("H", -0.50))):
            with self.subTest(collection=str(bad)):
                with self.assertRaises(ValueError):
                    grade_joint_matrix(point(0, 0), 0, 0, asian_lines=bad)

    def test_joint_mass_and_brier_ranges(self):
        rng = random.Random(39)
        for _ in range(50):
            grid = [[rng.random() for _ in range(5)] for _ in range(6)]
            total = sum(map(sum, grid))
            grid = [[p / total for p in row] for row in grid]
            grade = grade_joint_matrix(grid, 1, 2,
                                       asian_lines=(("H", -1.75), ("A", .25)))
            self.assertAlmostEqual(
                sum(grade["probabilities"][k] for k in ("H", "D", "A")), 1, places=9)
            self.assertGreaterEqual(grade["one_x_two_brier"], 0)
            self.assertLessEqual(grade["one_x_two_brier"], 2)
            for row in grade["asian"]:
                self.assertAlmostEqual(sum(row["probabilities"].values()), 1, places=9)
                self.assertGreaterEqual(row["five_way_brier"], 0)
                self.assertLessEqual(row["five_way_brier"], 2)


if __name__ == "__main__":
    unittest.main()
