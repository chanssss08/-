"""Odds-free M100 xG quarter-line settlements, research only.

No market quotes, institutional intent, calibrated value or bets are inferred.
"""
from __future__ import annotations

import math
from model import score_matrix
from scripts.backtest_asian_handicap import handicap_components

LABELS = ("win", "half_win", "push", "half_loss", "loss")
TOTAL_LINES = (1.5, 2.0, 2.25, 2.5, 2.75, 3.0, 3.25, 3.5, 4.0, 4.5)
HOME_HANDICAPS = (-1.5, -1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.5)


def settle(margin: int, components: list[float]) -> str:
    outcomes = ["win" if margin + line > 1e-9 else "loss" if margin + line < -1e-9 else "push"
                for line in components]
    if len(set(outcomes)) == 1:
        return outcomes[0]
    if sorted(outcomes) == ["push", "win"]:
        return "half_win"
    if sorted(outcomes) == ["loss", "push"]:
        return "half_loss"
    raise ValueError("unrepresentable_split_stake_settlement")


def market_free_line_projection(home_mean, away_mean, *, total_lines=TOTAL_LINES,
                                home_handicaps=HOME_HANDICAPS, matrix_override=None):
    """Five-way probabilities from the same unmodified independent Poisson matrix."""
    # Validate caller-supplied lines before matrix construction. Reject large
    # batches and unhashable/non-numeric values with a consistent ValueError.
    if (not isinstance(total_lines, (tuple, list)) or not isinstance(home_handicaps, (tuple, list))
            or not 1 <= len(total_lines) <= 32 or not 1 <= len(home_handicaps) <= 32):
        raise ValueError("nonempty_bounded_line_sets_required")
    def valid(lines, *, total):
        if any(type(x) not in (int, float) or not math.isfinite(x)
               or abs(x) > 20 or (total and x <= 0)
               or handicap_components(x) is None for x in lines):
            raise ValueError("invalid_or_duplicate_quarter_line")
        if len(set(lines)) != len(lines):
            raise ValueError("invalid_or_duplicate_quarter_line")
    valid(total_lines, total=True)
    valid(home_handicaps, total=False)
    from m100_score_dependence import validate_matrix
    matrix = (score_matrix(home_mean, away_mean, max_goals=30)
              if matrix_override is None else validate_matrix(matrix_override))

    def compute(line, market):
        sides = ("over", "under") if market == "totals" else ("home", "away")
        acc = {side: {x: 0.0 for x in LABELS} for side in sides}
        components = handicap_components(line)
        for h, row in enumerate(matrix):
            for a, p in enumerate(row):
                margin = h + a if market == "totals" else h - a
                for side in sides:
                    signed = 1 if side in ("home", "over") else -1
                    legs = [signed * c for c in components]
                    if market == "totals":
                        legs = [-signed * c for c in components]
                    acc[side][settle(signed * margin, legs)] += p
        for side in sides:
            if not math.isclose(math.fsum(acc[side].values()), 1.0, abs_tol=1e-10):
                raise ValueError("settlement_mass_not_conserved")
        return {side: {label: round(acc[side][label], 8) for label in LABELS}
                for side in sides}

    return {
        "status": ("UNCALIBRATED_ODDS_FREE_LINE_PROJECTIONS" if matrix_override is None
                   else "UNCALIBRATED_CORRELATED_ODDS_FREE_LINE_PROJECTIONS"),
        "model_scope": "M100_HISTORICAL_XG_RESEARCH",
        "totals": {str(line): compute(line, "totals") for line in total_lines},
        "asian_handicap_home_line": {str(line): compute(line, "asian_handicap") for line in home_handicaps},
        "handicap_home_line_definition": "home_goal_margin_plus_home_handicap",
        "goal_line_definition": "over_wins_when_total_goals_exceeds_line",
        "market_prices_used": False, "observed_bookmaker_lines_claimed": False,
        "lineups_used": False, "odds_required": False,
        "calibrated": False, "production_ready": False,
        "selection_recommendation": "NO_CALL",
        "interpretation": "Model-only five-way quarter-line settlements; NOT actual opening/latest markets, fair prices, bookmaker intent, verified value or a bet suggestion.",
    }
