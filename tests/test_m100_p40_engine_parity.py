"""P4.0 compatibility tests against the existing M100 totals settlement engine.

These prevent two quarter-line implementations from silently disagreeing.
No odds-derived ROI or live recommendation is asserted; price=2 is a dummy
valid number used only because the legacy function requires a price mapping.
"""
import random
import unittest

from m100_engine import settlement_projection
from scripts.m100_p40_total_line_replay import grade_total_lines


class P40LegacySettlementParityTests(unittest.TestCase):
    def test_all_quarter_line_masses_match_existing_engine(self):
        rng = random.Random(400)
        for trial in range(15):
            grid = [[rng.random() for _ in range(5)] for _ in range(5)]
            total = sum(map(sum, grid))
            grid = [[value / total for value in row] for row in grid]
            for line in (2.0, 2.25, 2.5, 2.75, 3.0, 3.25, 3.5, 4.75):
                with self.subTest(trial=trial, line=line):
                    prior = settlement_projection(grid, "totals", line,
                                                  {"over": 2.0, "under": 2.0})
                    current = grade_total_lines(grid, 2, 1,
                                                total_lines=(("OVER", line),
                                                             ("UNDER", line)))
                    for current_card, old_key in zip(current, ("over", "under")):
                        for label in ("win", "half_win", "push", "half_loss", "loss"):
                            self.assertAlmostEqual(current_card["probabilities"][label],
                                                   prior[old_key][label], places=9)

    def test_single_result_reference_masses_match_legacy_engine(self):
        for h, a in ((0, 0), (0, 1), (2, 1), (4, 0)):
            grid = [[0.] * 6 for _ in range(6)]
            grid[h][a] = 1.
            for line in (2.25, 2.75, 3.25):
                old = settlement_projection(grid, "totals", line,
                                            {"over": 2.0, "under": 2.0})
                now = grade_total_lines(grid, h, a,
                                        total_lines=(("OVER", line), ("UNDER", line)))
                for row, side in zip(now, ("over", "under")):
                    self.assertEqual(row["probabilities"][row["settlement"]], 1.)
                    self.assertEqual(old[side][row["settlement"]], 1.)


if __name__ == "__main__":
    unittest.main()
