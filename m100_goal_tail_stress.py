"""M100 score-total tail stress: shared match-tempo uncertainty, research only.

A Gamma(k,k) random multiplier V applied to both Poisson goal rates creates a
negative-binomial total-goal distribution with the SAME original mean. This is
an optional model-specification sensitivity test, never an empirically fitted
variance, a betting edge or permission to change the M100 base probability.
"""
from __future__ import annotations

import math

STRESS_DISPERSIONS = (0.0, 0.10, 0.20)
MAX_MEAN_EACH = 8.0


def _mean(value):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not 0 <= value <= MAX_MEAN_EACH):
        raise ValueError("unsupported_measured_xg_goal_mean")
    return float(value)


def total_goal_distribution(total_mean, *, tempo_dispersion=0.0):
    """Exact P(total=n) for 0..7; tail beyond 7 from conserved mass.

    The analytical negative-binomial recurrence avoids any score-matrix
    truncation and includes 8+ goals. d=0 is the ordinary Poisson limit.
    """
    if (type(total_mean) not in (int, float) or not math.isfinite(total_mean)
            or not 0 <= total_mean <= 2 * MAX_MEAN_EACH):
        raise ValueError("unsupported_total_goal_mean")
    if (type(tempo_dispersion) not in (int, float)
            or not math.isfinite(tempo_dispersion)
            or not 0 <= tempo_dispersion <= 0.4):
        raise ValueError("unsupported_tempo_dispersion")
    total = float(total_mean)
    d = float(tempo_dispersion)
    k = 1/d if d else None
    q = total/(total+k) if d else None
    zero = math.exp(-total) if not d else math.exp(-math.log1p(d*total)/d)
    pmf = [zero]
    for n in range(1, 8):
        ratio = (total/n if not d else (k+n-1)/n * q)
        pmf.append(pmf[-1] * ratio)
    masses = {}
    for n, p in enumerate(pmf):
        masses[str(n)] = round(p, 10)
    def survival(threshold):
        raw = 1.0 - math.fsum(pmf[:threshold])
        if raw < -1e-11 or raw > 1 + 1e-11:
            raise ValueError("nonconserved_total_goal_probability")
        return max(0.0, min(1.0, raw))
    tails = {f"{n}plus": round(survival(n), 10) for n in (4,5,6,7,8)}
    half_lines = {
        str(n + 0.5): {"over": round(survival(n+1), 10),
                       "under": round(1-survival(n+1), 10)}
        for n in range(0, 7)
    }
    return {
        "goal_mean": total,
        "tempo_dispersion": d,
        "goal_total_variance": round(total + d*total*total, 8),
        "exact_0_through_7": masses,
        "probability_0_or_1": round(math.fsum(pmf[:2]), 10),
        "probability_2_or_3": round(math.fsum(pmf[2:4]), 10),
        "probability_4plus": tails["4plus"],
        "tail_probabilities": tails,
        "half_goal_line_probabilities": half_lines,
        "tail_mass_not_matrix_truncated": True,
    }



def shared_tempo_score_matrix(home_mean, away_mean, *, tempo_dispersion,
                              max_goals=30):
    """Full joint score probabilities under one shared Gamma-Poisson tempo.

    For V~Gamma(1/d, 1/d), H|V~Poisson(home_mean*V) and
    A|V~Poisson(away_mean*V), so total goals are negative binomial while
    marginal means stay unchanged. This is a research counterfactual.
    Do NOT silently fit d to a small recalled postmatch sample.

    Rejection on excessive >30-side mass avoids normalizing away material
    tail probability and pretending the finite grid is complete.
    """
    h, a = _mean(home_mean), _mean(away_mean)
    if (tempo_dispersion not in (0.10, 0.20)
            or type(tempo_dispersion) not in (int, float)
            or type(max_goals) is not int or max_goals != 30):
        raise ValueError("predeclared_tempo_dispersion_and_30_goal_grid_required")
    from m100_score_dependence import validate_matrix
    d = float(tempo_dispersion)
    k = 1.0 / d
    common = k + h + a
    p_home, p_away = h / common, a / common
    matrix = [[0.0 for _ in range(max_goals + 1)]
              for _ in range(max_goals + 1)]
    matrix[0][0] = math.exp(-math.log1p(d * (h + a)) / d)
    for home in range(max_goals + 1):
        if home:
            matrix[home][0] = (matrix[home - 1][0]
                               * (k + home - 1) / home * p_home)
        for away in range(1, max_goals + 1):
            matrix[home][away] = (matrix[home][away - 1]
                                  * (k + home + away - 1) / away * p_away)
    captured = math.fsum(v for row in matrix for v in row)
    if (not math.isfinite(captured) or captured <= 0
            or abs(captured - 1) > 1e-8):
        raise ValueError("shared_tempo_unrepresented_31x31_score_tail")
    if h + a == 0 and matrix[0][0] != 1:
        raise ValueError("shared_tempo_zero_goals_not_conserved")
    return validate_matrix([[v / captured for v in row] for row in matrix])

def audit_goal_tail_stress(home_mean, away_mean):
    """Preserve original model output; show two predeclared tempo perturbations."""
    h, a = _mean(home_mean), _mean(away_mean)
    total = h + a
    scenarios = {
        "independent_poisson_reference": total_goal_distribution(total, tempo_dispersion=0),
        "shared_tempo_d0_10": total_goal_distribution(total, tempo_dispersion=0.10),
        "shared_tempo_d0_20": total_goal_distribution(total, tempo_dispersion=0.20),
    }
    initial = scenarios["independent_poisson_reference"]
    diffs = {}
    for key in ("shared_tempo_d0_10", "shared_tempo_d0_20"):
        candidate = scenarios[key]
        diffs[key] = {
            "zero_goal_probability_delta": round(
                candidate["exact_0_through_7"]["0"]-
                initial["exact_0_through_7"]["0"], 10),
            "four_plus_probability_delta": round(
                candidate["probability_4plus"]-initial["probability_4plus"], 10),
            "six_plus_probability_delta": round(
                candidate["tail_probabilities"]["6plus"]-
                initial["tail_probabilities"]["6plus"], 10),
            "eight_plus_probability_delta": round(
                candidate["tail_probabilities"]["8plus"]-
                initial["tail_probabilities"]["8plus"], 10),
        }
    return {
        "status": "UNFITTED_GOAL_TOTAL_TAIL_SENSITIVITY_RESEARCH_ONLY",
        "original_mean_goals": {"home": h, "away": a, "total": total},
        "scenarios": scenarios,
        "scenario_minus_poisson_reference_probability": diffs,
        "stress_parameters_predeclared_not_fitted_to_recent_results": True,
        "shared_tempo_is_a_hypothesis_not_measured_injuries_or_fatigue": True,
        "underlying_1x2_forecast_unchanged": True,
        "original_score_matrix_untouched": True,
        "poisson_reference_not_necessarily_the_selected_model_variant": True,
        "market_prices_or_lineups_used": False,
        "proven_forward_accuracy_or_improvement": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
        "interpretation": (
            "Extra 0-0 and high-score tail scenarios test a hypothetical "
            "shared match tempo. No dispersion setting is calibrated, "
            "selected from recent scores, or blended into M100 forecasts."),
    }
