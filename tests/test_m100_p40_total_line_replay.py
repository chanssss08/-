"""P4.0 total quarter line tests: source grids are synthetic and uncalibrated."""
import random
import unittest

from scripts.m100_p40_total_line_replay import (
    grade_all_markets, grade_total_lines, settle_total,
)


def matrix(h, a, n=6):
    values = [[0.] * n for _ in range(n)]
    values[h][a] = 1.
    return values


class P40AsianTotalTests(unittest.TestCase):
    def test_over_275_at_three_half_win(self):
        self.assertEqual(settle_total(3, side="OVER", line=2.75), "half_win")
        self.assertEqual(settle_total(3, side="UNDER", line=2.75), "half_loss")

    def test_over_325_at_three_half_loss(self):
        self.assertEqual(settle_total(3, side="OVER", line=3.25), "half_loss")
        self.assertEqual(settle_total(3, side="UNDER", line=3.25), "half_win")

    def test_integer_push(self):
        self.assertEqual(settle_total(3, side="OVER", line=3.), "push")
        self.assertEqual(settle_total(3, side="UNDER", line=3.), "push")

    def test_zero_zero_under_and_4_nil_over(self):
        self.assertEqual(settle_total(0, side="UNDER", line=2.75), "win")
        self.assertEqual(settle_total(4, side="OVER", line=2.75), "win")
        self.assertEqual(settle_total(1, side="OVER", line=2.5), "loss")

    def test_valid_point_matrix_scoring(self):
        result = grade_total_lines(matrix(2, 1), 2, 1, total_lines=(("OVER", 2.75), ("UNDER", 2.75)))
        self.assertEqual(result[0]["settlement"], "half_win")
        self.assertEqual(result[1]["settlement"], "half_loss")
        self.assertEqual(result[0]["five_way_brier"], 0)
        self.assertEqual(result[1]["five_way_brier"], 0)

    def test_over_under_complements_all_five_settlements(self):
        for total in range(0, 10):
            for line in (2.0, 2.25, 2.5, 2.75, 3., 3.25, 3.5, 3.75):
                a = settle_total(total, side="OVER", line=line)
                b = settle_total(total, side="UNDER", line=line)
                self.assertEqual((a,b) in {("win", "loss"), ("loss", "win"),
                                            ("half_win", "half_loss"), ("half_loss", "half_win"),
                                            ("push", "push")}, True)

    def test_invalid_types_or_lines_rejected(self):
        for line in (True, None, float("nan"), -0.25, 2.3, 21, "garbage"):
            with self.subTest(line=line):
                with self.assertRaises(ValueError):
                    settle_total(2, side="OVER", line=line)
        with self.assertRaises(ValueError):
            settle_total(True, side="OVER", line=2.5)
        with self.assertRaises(ValueError):
            settle_total(2, side="HOME", line=2.5)

    def test_duplicate_and_malformed_line_rejected(self):
        for rows in ([('OVER', 2.5)], (("OVER", 2.5), ("OVER", "2.50")), (("OVER", 2.5, "x"),)):
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):
                    grade_total_lines(matrix(2, 1), 2, 1, total_lines=rows)

    def test_random_grids_unit_mass_and_opposing_probs(self):
        r = random.Random(40)
        for _ in range(50):
            raw = [[r.random() for _ in range(7)] for _ in range(5)]
            s = sum(map(sum, raw))
            grid = [[x / s for x in row] for row in raw]
            result = grade_total_lines(grid, 2, 1, total_lines=(("OVER", 2.75), ("UNDER", 2.75), ("OVER", 3.25)))
            for block in result:
                self.assertAlmostEqual(sum(block['probabilities'].values()), 1, places=9)
                self.assertTrue(0 <= block['five_way_brier'] <= 2.00000001)

    def test_joint_wrapper_propagates_source_and_fails_if_missing(self):
        got = grade_all_markets(matrix(2, 1), 2, 1, total_lines=(("OVER", 2.75),))
        self.assertFalse(got['production_ready'])
        self.assertFalse(got['kickoff_source_timestamps_independently_attested'])
        self.assertTrue(got['joint_market_score_is_not_sum_of_correlated_briers'])
        with self.assertRaises(ValueError):
            grade_all_markets(None, 2, 1, total_lines=(("OVER", 2.75),))


if __name__ == '__main__':
    unittest.main()
