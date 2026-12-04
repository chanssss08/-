"""M100 P3.0: mutually consistent goal-shape diagnostics from ONE score grid.

Motivation: an over-2.5 forecast does not imply that both teams score.
Neither the 2026-11-16 eight-game review nor this diagnostic is a license to
retrain or choose betting directions. No odds, postmatch labels or lineup inputs.
"""
from __future__ import annotations

import math


def profile_goal_shape(matrix):
    """Identify unilateral high scores and over/BTTS overlap without refitting.

    Accept any complete nonempty rectangular nonnegative unit-mass score grid;
    both axes count exact integer goals. For short grids, unrepresented scores
    have zero mass. All event probabilities are aggregated from the same cells.
    """
    if (not isinstance(matrix, list) or not matrix or
            not isinstance(matrix[0], list) or not matrix[0] or
            any(not isinstance(row, list) or len(row) != len(matrix[0])
                for row in matrix)):
        raise ValueError("goal_shape_invalid_score_grid")
    if any(type(p) not in (float, int) or not math.isfinite(p) or p < 0
           for row in matrix for p in row):
        raise ValueError("goal_shape_invalid_score_probability")
    mass = math.fsum(p for row in matrix for p in row)
    if abs(mass - 1.0) > 1e-10:
        raise ValueError("goal_shape_probability_mass_not_one")

    def prob(test):
        return math.fsum(p for home, row in enumerate(matrix)
                         for away, p in enumerate(row) if test(home, away))

    over = prob(lambda h, a: h + a >= 3)
    over_and_btts = prob(lambda h, a: h + a >= 3 and h > 0 and a > 0)
    over_and_nobtts = prob(lambda h, a: h + a >= 3 and (h == 0 or a == 0))
    btts_yes = prob(lambda h, a: h > 0 and a > 0)
    one_sided_three = over_and_nobtts  # 3-0, 0-3, 4-0, 0-4, etc.
    high_one_sided_five = prob(
        lambda h, a: h + a >= 5 and (h == 0 or a == 0))
    events = {
        "over_2_5": over,
        "over_3_5": prob(lambda h, a: h + a >= 4),
        "over_4_5": prob(lambda h, a: h + a >= 5),
        "total_6plus": prob(lambda h, a: h + a >= 6),
        "btts_yes": btts_yes,
        "both_teams_score_and_over_2_5": over_and_btts,
        "over_2_5_without_btts": over_and_nobtts,
        "one_sided_3plus": one_sided_three,
        "one_sided_5plus": high_one_sided_five,
        "home_scores_3plus": prob(lambda h, a: h >= 3),
        "away_scores_3plus": prob(lambda h, a: a >= 3),
        "either_team_scores_3plus": prob(lambda h, a: h >= 3 or a >= 3),
        "home_wins_by_3plus": prob(lambda h, a: h - a >= 3),
        "away_wins_by_3plus": prob(lambda h, a: a - h >= 3),
    }
    if (abs(over - over_and_btts - over_and_nobtts) > 1e-10 or
            over_and_btts > btts_yes + 1e-10 or
            high_one_sided_five > one_sided_three + 1e-10 or
            any(v < -1e-12 or v > 1 + 1e-12 for v in events.values())):
        raise ValueError("goal_shape_event_partition_inconsistent")

    headline = {
        score: matrix[int(score.split("-")[0])][int(score.split("-")[1])]
        if int(score.split("-")[0]) < len(matrix)
        and int(score.split("-")[1]) < len(matrix[0]) else 0.0
        for score in ("3-0", "0-3", "4-0", "0-4", "5-0", "0-5")
    }
    return {
        "status": "ASSESSED_GOAL_SHAPE_RESEARCH_ONLY",
        "source": "SAME_SCORE_MATRIX_AS_STRUCTURAL_1X2_AND_TOTALS",
        "events": {k: round(v, 9) for k, v in events.items()},
        "over_2_5_partition": {
            "both_teams_score": round(over_and_btts, 9),
            "only_one_team_scores": round(over_and_nobtts, 9),
        },
        "conditional_given_over_2_5": {
            "btts_yes": round(over_and_btts / over, 9) if over else None,
            "btts_no": round(over_and_nobtts / over, 9) if over else None,
        },
        "selected_unilateral_score_probabilities": {
            k: round(v, 9) for k, v in headline.items()},
        "disjoint_partition_checked": True,
        "additional_weight_applied": False,
        "independent_prospective_calibration_passed": False,
        "betting_direction_authorized": False,
        "production_ready": False,
    }
