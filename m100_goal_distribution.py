"""M100 independent-xG goal distribution diagnostics, not a new betting signal.

Full tail masses prevent automatically summarizing every football match as
"2–3 goals". Model uncalibrated; these numbers are descriptive research
distributions only, and no odds/lineup data are used.
"""
from __future__ import annotations

import math

from model import score_matrix

GOAL_BUCKETS = ("0", "1", "2", "3", "4+")


def audit_goal_distribution(home_mean, away_mean, *, score_count=8, matrix_override=None):
    if (type(score_count) is not int or not 1 <= score_count <= 20):
        raise ValueError("invalid_top_score_count")
    # score_matrix already rejects absent, NaN, infinite, negative and
    # out-of-range means and normalizes its full 0..30 marginal score mass.
    from m100_score_dependence import validate_matrix
    matrix = (score_matrix(home_mean, away_mean, max_goals=30)
              if matrix_override is None else validate_matrix(matrix_override))
    totals = [0.0] * 4
    tail = both = 0.0
    raw_scores = []
    for h, row in enumerate(matrix):
        for a, probability in enumerate(row):
            if h+a <= 3:
                totals[h+a] += probability
            else:
                tail += probability
            if h > 0 and a > 0:
                both += probability
            raw_scores.append((probability, h, a))
    masses = totals + [tail]
    # Compute paired half-goal totals from the same unrounded score matrix.
    by_total = [0.0] * 61
    for h, score_row in enumerate(matrix):
        for a, p in enumerate(score_row):
            by_total[h + a] += p
    # Preserve full independent-xG score-matrix probability mass in 5+, 6+
    # and 8+ tails, instead of forcing rare outcomes into 2–3 goals.
    extended_high_goals = {
        f"{cutoff}+": round(math.fsum(by_total[cutoff:]), 8)
        for cutoff in (4, 5, 6, 7, 8)
    }
    if any(extended_high_goals[f"{x}+"] + 1e-8 <
           extended_high_goals[f"{x+1}+"] for x in (4, 5, 6, 7)):
        raise ValueError("nonmonotonic_extended_total_goal_tails")
    half_goal_lines = {}
    previous_over = 1.0
    for line in (0.5, 1.5, 2.5, 3.5, 4.5):
        under = math.fsum(by_total[:int(line) + 1])
        over = math.fsum(by_total[int(line) + 1:])
        if not math.isclose(under + over, 1.0, rel_tol=0, abs_tol=1e-10):
            raise ValueError("unconserved_goal_line_mass")
        if over > previous_over + 1e-10:
            raise ValueError("nonmonotonic_over_goal_probabilities")
        previous_over = over
        half_goal_lines[str(line)] = {"over": round(over, 8), "under": round(under, 8)}
    if not math.isclose(math.fsum(masses), 1.0, rel_tol=0, abs_tol=1e-10):
        raise ValueError("goal_probability_mass_not_normalized")
    raw_scores.sort(key=lambda item: (-item[0], item[1], item[2]))
    top = [{"score": f"{h}-{a}", "probability": round(p, 8)}
           for p, h, a in raw_scores[:score_count]]
    return {
        "status": ("UNCALIBRATED_INDEPENDENT_XG_DISTRIBUTION" if matrix_override is None
                   else "UNCALIBRATED_RESEARCH_LOW_SCORE_DEPENDENCE"),
        "model_scope": "M100_HISTORICAL_XG_RESEARCH",
        "prediction_scope": "GOAL_DISTRIBUTION_DIAGNOSTIC",
        "goal_means": {"home": home_mean, "away": away_mean,
                       "total": home_mean + away_mean},
        "exact_goals_0_to_3_and_4plus": {
            key: round(p, 8) for key,p in zip(GOAL_BUCKETS,masses)},
        "probability_0_or_1_total": round(totals[0] + totals[1], 8),
        "probability_2_or_3_total": round(totals[2] + totals[3], 8),
        "probability_4plus_total": round(tail, 8),
        "extended_goal_tail_probability": extended_high_goals,
        "score_matrix_tail_not_forced_to_2_or_3_goals": True,
        "both_teams_to_score": round(both, 8),
        "half_goal_line_probabilities": half_goal_lines,
        "half_goal_line_checks": {"complementary": True, "over_monotone_nonincreasing": True},
        "top_scorelines": top,
        "cumulative_top_scoreline_mass": round(sum(x[0] for x in raw_scores[:score_count]), 8),
        "model_goal_tail_mass_checked": True,
        "historical_calibration_verified": False,
        "independent_temporal_holdout_verified": False,
        "market_inputs_used": False,
        "lineup_inputs_used": False,
        "selection_recommendation": "NO_CALL",
        "production_ready": False,
        "interpretation": "Research score probabilities only, not verified score accuracy, market value, over/under betting signal or calibrated expected goal tail.",
    }
