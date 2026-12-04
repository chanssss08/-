"""Research-only proper scoring of observed Asian handicap SETTLEMENT outcomes.

No bookmaker prices, returns, real orders or margin-vig model. Five-class
settlements are WIN / HALF_WIN / PUSH / HALF_LOSS / LOSS from the exact same
unmodified 31x31 score matrix used for 1X2, totals, exact score and BTTS.
"""
from __future__ import annotations

import math

from m100_score_dependence import validate_matrix
from scripts.backtest_asian_handicap import handicap_components

LABELS = ("win", "half_win", "push", "half_loss", "loss")
HOME_LINES = (-1.0, -0.25, 0.25, 1.0)
KEYS = {
    -1.0: "asian_home_minus_1_brier",
    -0.25: "asian_home_minus_0_25_brier",
    0.25: "asian_home_plus_0_25_brier",
    1.0: "asian_home_plus_1_brier",
}


def _settle(margin, components):
    legs = ["win" if margin + line > 1e-9 else
            "loss" if margin + line < -1e-9 else "push"
            for line in components]
    if len(set(legs)) == 1:
        return legs[0]
    if set(legs) == {"win", "push"}:
        return "half_win"
    if set(legs) == {"loss", "push"}:
        return "half_loss"
    raise ValueError("unsupported_quarter_line_legs")


def grade_handicap_settlements(matrix, actual_home_goals, actual_away_goals,
                               *, home_lines=HOME_LINES):
    validate_matrix(matrix)
    if (type(actual_home_goals) is not int
            or type(actual_away_goals) is not int
            or not 0 <= actual_home_goals <= 50
            or not 0 <= actual_away_goals <= 50):
        raise ValueError("invalid_real_90min_result")
    if (not isinstance(home_lines, tuple)
            or not home_lines
            or any(type(x) not in (int, float) or x not in HOME_LINES
                   for x in home_lines)
            or len(set(home_lines)) != len(home_lines)):
        raise ValueError("unsupported_handicap_research_line")
    margin_mass = [0.0] * 61
    for home, row in enumerate(matrix):
        for away, p in enumerate(row):
            margin_mass[home-away+30] += p
    if abs(math.fsum(margin_mass) - 1) > 1e-10:
        raise ValueError("handicap_margin_probability_not_conserved")
    results = {}
    actual_margin = actual_home_goals - actual_away_goals
    for home_line in home_lines:
        components = handicap_components(home_line)
        if components is None:
            raise ValueError("unsupported_handicap_research_line")
        probabilities = {label: 0.0 for label in LABELS}
        for i, mass in enumerate(margin_mass):
            probabilities[_settle(i-30, components)] += mass
        if abs(math.fsum(probabilities.values()) - 1) > 1e-10:
            raise ValueError("handicap_outcome_probability_not_conserved")
        actual = _settle(actual_margin, components)
        results[KEYS[home_line]] = math.fsum(
            (probabilities[k] - (k == actual)) ** 2 for k in LABELS)
    return results
