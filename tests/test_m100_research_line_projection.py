"""Verify M100 odds-free Asian quarter lines without fabricated market evidence."""
import copy
import math
import unittest

from m100_research_line_projection import market_free_line_projection, settle
from m100_engine import analyze, settlement_projection
from model import score_matrix
from test_m100_engine import envelope


class MarketFreeProjectionTests(unittest.TestCase):
    def test_quarter_line_half_win_and_half_loss(self):
        self.assertEqual(settle(0, [-0.5, 0]), "half_loss")
        self.assertEqual(settle(0, [0, 0.5]), "half_win")
        self.assertEqual(settle(2, [-0.5, 0]), "win")
        self.assertEqual(settle(-2, [0, 0.5]), "loss")

    def test_five_outcomes_conserve_mass_and_mirror(self):
        for h, a in ((0, 0), (0.5, 1.6), (1.2, 1.2), (2.3, 0.4), (8, 8)):
            with self.subTest(means=(h, a)):
                report = market_free_line_projection(h, a)
                for kind in ("totals", "asian_handicap_home_line"):
                    for sides in report[kind].values():
                        first, second = (sides[k] for k in sides)
                        self.assertAlmostEqual(sum(first.values()), 1, places=7)
                        self.assertAlmostEqual(sum(second.values()), 1, places=7)
                        self.assertAlmostEqual(first["win"], second["loss"], places=7)
                        self.assertAlmostEqual(first["half_win"], second["half_loss"], places=7)
                        self.assertAlmostEqual(first["push"], second["push"], places=7)
                self.assertEqual(report["selection_recommendation"], "NO_CALL")
                self.assertFalse(report["market_prices_used"])

    def test_integer_and_quarter_total_scoring(self):
        home, away = 1.3, 0.9
        report = market_free_line_projection(home, away)["totals"]
        p2 = math.exp(-(home + away)) * (home + away)**2 / 2
        self.assertAlmostEqual(report["2.0"]["over"]["push"], p2, places=7)
        self.assertAlmostEqual(report["2.25"]["over"]["half_loss"], p2, places=7)
        self.assertAlmostEqual(report["2.25"]["under"]["half_win"], p2, places=7)
        self.assertAlmostEqual(report["2.75"]["over"]["half_win"],
                               report["3.0"]["over"]["push"], places=7)

    def test_agrees_with_existing_theoretical_settlement(self):
        home, away = 1.2, 1.9
        matrix = score_matrix(home, away, max_goals=30)
        report = market_free_line_projection(home, away)
        for market, lines, field, prices in (
            ("totals", (2.0, 2.25, 2.5, 2.75, 3.0), "totals", {"over": 2, "under": 2}),
            ("asian_handicap", (-0.75, -0.25, 0.0, 0.25, 1.0),
             "asian_handicap_home_line", {"home": 2, "away": 2})):
            for line in lines:
                expected = settlement_projection(matrix, market, line, prices)
                actual = report[field][str(line)]
                for side, labels in actual.items():
                    for label, p in labels.items():
                        self.assertAlmostEqual(p, expected[side][label], places=7)

    def test_missing_bookmaker_odds_does_not_change_model(self):
        case = envelope()
        before = analyze(copy.deepcopy(case))
        changed = copy.deepcopy(case)
        changed["market_quotes"] = {}
        after = analyze(changed)
        self.assertEqual(before["odds_free_line_projection"], after["odds_free_line_projection"])
        self.assertEqual(before["research_forecast"]["probabilities"],
                         after["research_forecast"]["probabilities"])
        self.assertEqual(after["direction"], "NO_CALL")
        self.assertFalse(after["production_ready"])

    def test_missing_history_or_wrong_screenshot_identity_blocks_projection(self):
        blocked = analyze({"target": {}, "history": []})
        self.assertEqual(blocked["odds_free_line_projection"]["status"],
                         "NOT_AVAILABLE_RESEARCH_BLOCKED")
        case = envelope()
        case["screenshot_match_card"] = {"match_code": "周六006",
                                        "competition": "League", "home_team": "Home",
                                        "away_team": "Away", "screenshot_odds": 1.5}
        blocked = analyze(case)
        self.assertNotIn("totals", blocked["odds_free_line_projection"])

    def test_malformed_line_containers_are_rejected_before_matrix_work(self):
        from unittest.mock import patch
        bad = ([{}], [[2.5]], [{1}], [float("nan")],
               [1.0, 1], [0.25 * i for i in range(1, 34)])
        for lines in bad:
            with self.subTest(lines=str(lines)[:80]):
                with patch("m100_research_line_projection.score_matrix",
                           side_effect=AssertionError("matrix must not be evaluated")):
                    with self.assertRaises(ValueError):
                        market_free_line_projection(1.1, 1.2, total_lines=lines)

    def test_bad_handicap_line_batches_are_rejected_before_matrix_work(self):
        from unittest.mock import patch
        for lines in ([{}], [False], [1, 1.0],
                      [-4.0 + 0.25 * i for i in range(33)]):
            with self.subTest(lines=str(lines)[:80]):
                with patch("m100_research_line_projection.score_matrix",
                           side_effect=AssertionError("matrix must not be evaluated")):
                    with self.assertRaises(ValueError):
                        market_free_line_projection(1.1, 1.2, home_handicaps=lines)

    def test_invalid_means_and_lines_rejected(self):
        for lines in ([], [2.5, 2.5], [2.13], [True], [float("nan")], [-0.5]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                market_free_line_projection(1, 1, total_lines=lines)
        with self.assertRaises(ValueError):
            market_free_line_projection(None, 2)


if __name__ == "__main__":
    unittest.main()
