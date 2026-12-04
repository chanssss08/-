"""M100 P4.0: quarter-goal O/U settlement and same-grid joint market research.

No bookmaker prices or fitted adjustments. Never infer a pre-match grid from
observed goals. This module cannot independently authenticate freeze timing.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math

from scripts.m100_p39_joint_market_replay import (
    _goals, _score_grid, grade_joint_matrix,
)

LABELS = ("win", "half_win", "push", "half_loss", "loss")
SIDES = ("OVER", "UNDER")
INVERT = dict(zip(LABELS, reversed(LABELS)))


def _total_components(line):
    """Return 1 or 2 half-goal or integer legs of a quarter-goal total line."""
    if type(line) not in (float, int, str, Decimal):
        raise ValueError("p40_total_line_invalid_type")
    try:
        value = Decimal(str(line))
    except InvalidOperation as exc:
        raise ValueError("p40_total_line_invalid_decimal") from exc
    if (not value.is_finite() or not (Decimal("0") <= value <= Decimal("20"))
            or value * 4 != (value * 4).to_integral_value()):
        raise ValueError("p40_total_line_not_nonnegative_quarter_goal")
    quarter = int(value * 4)
    if quarter % 2:
        return ((quarter - 1) / 4, (quarter + 1) / 4)
    return (quarter / 4,)


def settle_total(goals, *, side, line):
    """Asian total-line settlement with exact quarter-goal split semantics."""
    if type(goals) is not int or goals < 0 or goals > 100:
        raise ValueError("p40_total_goals_invalid")
    if side not in SIDES:
        raise ValueError("p40_total_side_invalid")
    outcomes = []
    for component in _total_components(line):
        delta = goals - component if side == "OVER" else component - goals
        outcomes.append("win" if delta > 1e-9 else "loss" if delta < -1e-9 else "push")
    labels = set(outcomes)
    if len(labels) == 1:
        return outcomes[0]
    if labels == {"win", "push"}:
        return "half_win"
    if labels == {"loss", "push"}:
        return "half_loss"
    raise ValueError("p40_total_quarter_settlement_invalid")


def grade_total_lines(grid, home, away, *, total_lines):
    """Grade multiple OVER/UNDER reference lines against one unchanged grid.

    Lines are tuples of ("OVER"|"UNDER", line). One scorecard per line; no
    automatic aggregation across correlated markets or bet recommendations.
    """
    grid = _score_grid(grid)
    _goals(home, away)
    if not isinstance(total_lines, tuple):
        raise ValueError("p40_total_lines_must_be_tuple")
    keys = set()
    checked = []
    for entry in total_lines:
        if not isinstance(entry, tuple) or len(entry) != 2 or entry[0] not in SIDES:
            raise ValueError("p40_invalid_total_line_entry")
        components = _total_components(entry[1])
        identity = (entry[0], components)
        if identity in keys:
            raise ValueError("p40_duplicate_total_market_line")
        keys.add(identity)
        checked.append((entry[0], entry[1], components))
    by_total = [0.] * (len(grid) + len(grid[0]) - 1)
    for h, row in enumerate(grid):
        for a, p in enumerate(row):
            by_total[h + a] += p
    if abs(math.fsum(by_total) - 1.) > 1e-10:
        raise ValueError("p40_total_grid_mass_not_conserved")
    results = []
    for side, line, _ in checked:
        mass = {key: 0. for key in LABELS}
        for total, p in enumerate(by_total):
            mass[settle_total(total, side=side, line=line)] += p
        if abs(math.fsum(mass.values()) - 1.) > 1e-10:
            raise ValueError("p40_total_outcome_mass_not_conserved")
        actual = settle_total(home + away, side=side, line=line)
        results.append({
            "side": side, "line": str(line), "settlement": actual,
            "probabilities": mass,
            "five_way_brier": math.fsum((mass[key] - (key == actual)) ** 2
                                        for key in LABELS),
        })
    # Over/Under on the same line are exactly opposing settlements, not
    # two independent bets or independent Brier observations.
    for i, (side, _line, components) in enumerate(checked):
        for j in range(i + 1, len(checked)):
            other_side, _, other_components = checked[j]
            if other_components != components or other_side == side:
                continue
            left, right = results[i], results[j]
            if (right["settlement"] != INVERT[left["settlement"]] or
                    any(abs(left["probabilities"][key] -
                            right["probabilities"][INVERT[key]]) > 1e-10
                        for key in LABELS)):
                raise ValueError("p40_over_under_complementarity_broken")
    return results


def grade_all_markets(grid, home, away, *, asian_lines=(), total_lines=()):
    """Source matrix passed unchanged through P3.9 and P4.0 research graders."""
    base = grade_joint_matrix(grid, home, away, asian_lines=asian_lines)
    totals = grade_total_lines(grid, home, away, total_lines=total_lines)
    return {
        **base,
        "asian_total_line_scores": totals,
        "joint_market_score_is_not_sum_of_correlated_briers": True,
        "market_prices_used": False,
        "kickoff_source_timestamps_independently_attested": False,
        "source_grid_must_be_frozen_before_kickoff": True,
        "selection_recommendation": "NO_CALL",
        "production_ready": False,
    }
