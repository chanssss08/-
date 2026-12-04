"""M100 P3.9: no-fit, same-grid multi-market grading for research shadow runs.

Only an independently preserved PRE-MATCH score grid may be evaluated. This
module cannot attest when a supplied matrix was produced; it rejects a missing
matrix rather than constructing one using a post-match result or post-match xG.
No odds, lineups, profit figures or changes to the live model are involved.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math

SIDES = ("H", "D", "A")
SETTLEMENTS = ("win", "half_win", "push", "half_loss", "loss")


def _score_grid(grid):
    if not isinstance(grid, list) or not grid or not isinstance(grid[0], list) or not grid[0]:
        raise ValueError("p39_missing_frozen_score_matrix")
    if len(grid) > 51 or len(grid[0]) > 51:
        raise ValueError("p39_invalid_grid_dimensions")
    width = len(grid[0])
    if any(not isinstance(row, list) or len(row) != width for row in grid):
        raise ValueError("p39_nonrectangular_score_matrix")
    if any(type(p) not in (float, int) or not math.isfinite(p) or p < 0
           for row in grid for p in row):
        raise ValueError("p39_invalid_cell_probability")
    if abs(math.fsum(p for row in grid for p in row) - 1) > 1e-10:
        raise ValueError("p39_score_matrix_mass_not_one")
    return grid


def _goals(home, away):
    if any(type(g) is not int or not 0 <= g <= 50 for g in (home, away)):
        raise ValueError("p39_invalid_fulltime_goals")


def _quarter_line(line):
    if type(line) not in (float, int, str, Decimal):
        raise ValueError("p39_invalid_asian_line")
    try:
        value = Decimal(str(line))
    except InvalidOperation as exc:
        raise ValueError("p39_invalid_asian_line") from exc
    if not value.is_finite() or not (-10 <= value <= 10) or (value * 4) != (value * 4).to_integral_value():
        raise ValueError("p39_asian_line_not_quarter_goal")
    count = int(value * 4)
    if count % 2:
        return ((count - 1) / 4, (count + 1) / 4)
    return (count / 4,)


def settle_asian(home, away, *, side, line):
    """Asian line is from the selected side's perspective: -0.25 means giving 0.25."""
    _goals(home, away)
    if side not in ("H", "A"):
        raise ValueError("p39_invalid_asian_side")
    margin = home - away if side == "H" else away - home
    legs = []
    for component in _quarter_line(line):
        x = margin + component
        legs.append("win" if x > 1e-9 else "loss" if x < -1e-9 else "push")
    unique = set(legs)
    if len(unique) == 1:
        return legs[0]
    if unique == {"win", "push"}:
        return "half_win"
    if unique == {"loss", "push"}:
        return "half_loss"
    raise ValueError("p39_asian_settlement_invalid")


def grade_joint_matrix(grid, home, away, *, asian_lines=()):
    """Grade supplied frozen score-grid against full-time result without refitting.

    asian_lines is a tuple of (side, quarter-goal line) pairs. Returns Brier
    scores, not bookmaker returns, and fails instead of fabricating absent data.
    """
    _score_grid(grid)
    _goals(home, away)
    if not isinstance(asian_lines, tuple):
        raise ValueError("p39_invalid_asian_line_collection")
    lines = []
    identities = set()
    for entry in asian_lines:
        if (not isinstance(entry, tuple) or len(entry) != 2 or
                entry[0] not in ("H", "A")):
            raise ValueError("p39_invalid_asian_entry")
        _quarter_line(entry[1])
        marker = (entry[0], tuple(_quarter_line(entry[1])))
        if marker in identities:
            raise ValueError("p39_duplicate_asian_line")
        identities.add(marker)
        lines.append(entry)
    prob = {"H": 0., "D": 0., "A": 0., "over_2_5": 0.,
            "btts_yes": 0., "zero_zero": 0., "total_4plus": 0.,
            "one_sided_3plus": 0., "home_margin_2plus": 0.,
            "away_margin_2plus": 0.}
    asian = [{label: 0. for label in SETTLEMENTS} for _ in lines]
    for h, row in enumerate(grid):
        for a, p in enumerate(row):
            prob["H" if h > a else "A" if a > h else "D"] += p
            if h + a >= 3:
                prob["over_2_5"] += p
            if h + a >= 4:
                prob["total_4plus"] += p
            if h > 0 and a > 0:
                prob["btts_yes"] += p
            if h == a == 0:
                prob["zero_zero"] += p
            if h + a >= 3 and (h == 0 or a == 0):
                prob["one_sided_3plus"] += p
            if h - a >= 2:
                prob["home_margin_2plus"] += p
            if a - h >= 2:
                prob["away_margin_2plus"] += p
            for k, (side, line) in enumerate(lines):
                asian[k][settle_asian(h, a, side=side, line=line)] += p
    if abs(math.fsum(prob[k] for k in SIDES) - 1) > 1e-10:
        raise ValueError("p39_1x2_mass_not_conserved")
    if (prob["one_sided_3plus"] > prob["over_2_5"] + 1e-10 or
            prob["total_4plus"] > prob["over_2_5"] + 1e-10):
        raise ValueError("p39_goal_tail_inconsistent")
    direction = "H" if home > away else "A" if away > home else "D"
    events = {
        "over_2_5": home + away >= 3,
        "btts_yes": home > 0 and away > 0,
        "zero_zero": home == away == 0,
        "total_4plus": home + away >= 4,
        "one_sided_3plus": home + away >= 3 and (home == 0 or away == 0),
        "home_margin_2plus": home - away >= 2,
        "away_margin_2plus": away - home >= 2,
    }
    grades = {
        "one_x_two_brier": math.fsum((prob[k] - (k == direction)) ** 2 for k in SIDES),
        "one_x_two_log_loss": -math.log(max(prob[direction], 1e-15)),
        "events_brier": {k: (prob[k] - int(v)) ** 2 for k, v in events.items()},
        "asian": [],
        "probabilities": prob,
        "actual": {"H": home, "A": away, "direction": direction, **events},
        "source_time_authenticated": False,
        "source_grid_must_be_preserved_before_kickoff": True,
        "postmatch_xg_used_to_predict": False,
        "new_model_weights_learned": False,
        "selection_recommendation": "NO_CALL",
        "production_ready": False,
    }
    for (side, line), masses in zip(lines, asian):
        if abs(math.fsum(masses.values()) - 1) > 1e-10:
            raise ValueError("p39_asian_mass_not_conserved")
        observed = settle_asian(home, away, side=side, line=line)
        grades["asian"].append({
            "side": side, "line": str(line), "settlement": observed,
            "probabilities": masses,
            "five_way_brier": math.fsum((p - (label == observed)) ** 2
                                         for label, p in masses.items()),
        })
    return grades
