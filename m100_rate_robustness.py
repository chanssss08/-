"""P2.4 predeclared xG-rate sensitivity on a single 31x31 score-model family.

This is an UNFITTED research diagnostic, never a corrected forecast or a
betting suggestion. No in-match event, latest score, bookmaker or lineup enters.
The same variant-specific score matrix is used for 1X2 and all total-goal
statistics; it is not a second, contradictory prediction model.
"""
from __future__ import annotations

import math

from m100_score_dependence import VARIANT as DC_VARIANT, research_score_matrix, validate_matrix

RATE_STRESS = 0.15  # fixed specification stress, NOT empirically estimated
SCENARIOS = {
    "baseline": (1.0, 1.0),
    "home_up_away_down": (1.0 + RATE_STRESS, 1.0 - RATE_STRESS),
    "home_down_away_up": (1.0 - RATE_STRESS, 1.0 + RATE_STRESS),
    "both_up": (1.0 + RATE_STRESS, 1.0 + RATE_STRESS),
    "both_down": (1.0 - RATE_STRESS, 1.0 - RATE_STRESS),
}
OUTCOMES = ("H", "D", "A")


def _mean(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 8:
        raise ValueError("xg_goal_mean_must_be_real_finite_and_0_to_8")
    return float(value)


def _matrix_events(matrix):
    validate_matrix(matrix)
    d = dict.fromkeys(OUTCOMES, 0.0)
    over25 = over35 = four = six = 0.0
    for h, row in enumerate(matrix):
        for a, mass in enumerate(row):
            key = "H" if h > a else "A" if h < a else "D"
            d[key] += mass
            goals = h + a
            if goals >= 3:
                over25 += mass
            if goals >= 4:
                over35 += mass
                four += mass
            if goals >= 6:
                six += mass
    if abs(math.fsum(d.values()) - 1) > 1e-10:
        raise ValueError("scenario_probability_mass_not_conserved")
    return {
        "1x2": d,
        "over_2_5": over25,
        "over_3_5": over35,
        "total_4plus": four,
        "total_6plus": six,
        "top_1x2": max(OUTCOMES, key=lambda outcome: d[outcome]),
    }


def audit_rate_robustness(home_mean, away_mean, *, research_variant="baseline"):
    """Stress +/-15% rates without modifying original or calibrated weights.

    Fragility means only sensitivity to a predeclared hypothetical perturbation,
    not a validated chance of an upset. A scenario beyond the underlying
    0..8 goal-mean domain fails closed rather than clipping inputs.
    """
    h, a = _mean(home_mean), _mean(away_mean)
    if not isinstance(research_variant, str) or not research_variant:
        raise ValueError("invalid_research_variant")
    for hm, am in SCENARIOS.values():
        if h * hm > 8 or a * am > 8:
            return {
                "status": "BLOCKED_STRESS_OUTSIDE_BASE_MODEL_DOMAIN",
                "issues": ["stress_rate_exceeds_0_to_8_score_matrix_domain"],
                "research_variant": research_variant,
                "underlying_forecast_unchanged": True,
                "production_ready": False,
                "selection_recommendation": "NO_CALL",
            }
    raw = {
        label: _matrix_events(research_score_matrix(h * hm, a * am,
                                                     variant=research_variant))
        for label, (hm, am) in SCENARIOS.items()
    }
    base = raw["baseline"]
    def bounds(name):
        vals = [raw[label][name] for label in SCENARIOS]
        return {"min": round(min(vals), 8), "max": round(max(vals), 8)}
    def crosses_half(name):
        vals = [raw[label][name] for label in SCENARIOS]
        return min(vals) <= 0.5 <= max(vals)
    top_switch = any(item["top_1x2"] != base["top_1x2"]
                     for item in raw.values())
    return {
        "status": "UNFITTED_RATE_ROBUSTNESS_RESEARCH_ONLY",
        "original_mean_goals": {"home": h, "away": a},
        "stress_fraction": RATE_STRESS,
        "selected_model_variant": research_variant,
        "score_matrix_family": ("dixon_coles" if research_variant == DC_VARIANT
                                else "independent_poisson"),
        "scenarios": {
            label: {"mean_goals": {"home": round(h * SCENARIOS[label][0], 8),
                                    "away": round(a * SCENARIOS[label][1], 8)},
                    "1x2": {k: round(x, 8) for k, x in item["1x2"].items()},
                    "top_1x2": item["top_1x2"],
                    **{name: round(item[name], 8) for name in
                       ("over_2_5", "over_3_5", "total_4plus", "total_6plus")}}
            for label, item in raw.items()
        },
        "fragility": {
            "1x2_top_direction_changes": top_switch,
            "draw_probability_range": {"min": round(min(item["1x2"]["D"] for item in raw.values()), 8),
                                       "max": round(max(item["1x2"]["D"] for item in raw.values()), 8)},
            "over_2_5_crosses_50_percent": crosses_half("over_2_5"),
            "over_3_5_crosses_50_percent": crosses_half("over_3_5"),
            "total_4plus_range": bounds("total_4plus"),
            "total_6plus_range": bounds("total_6plus"),
        },
        "all_scenarios_from_same_score_matrix_family": True,
        "stress_parameter_predeclared_not_fitted_to_chat_results": True,
        "recent_postmatch_scores_used": False,
        "bookmaker_market_prices_or_lineups_used": False,
        "underlying_forecast_unchanged": True,
        "improved_prospective_accuracy_proven": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }
