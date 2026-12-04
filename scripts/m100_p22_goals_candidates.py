"""P2.2 prior-date GOALS-only and fixed 50/50 xG-goals challengers.

Used only by retrospective same-fixture archive benchmarking. Historical
source publisher clocks were not authenticated before original kickoffs.
Past results are used as *features* only when the replay scheduler has
already advanced past that entire calendar day. No odds, lineup or tuning.
"""
from __future__ import annotations

import math
from historical_model import _estimate_prior_xg
from model import from_score_matrix, score_matrix

GOALS_ONLY = "goals_only"
GOALS_XG_50 = "goals_xg_blend_50"


def prior_goals_proxy(row):
    """Convert an earlier completed fixture into a goals-rated history row.

    The explicit field substitution is scoped ONLY to a prior-score candidate.
    It is not an observed-xG claim or a default xG feature imputation.
    """
    if (not isinstance(row, dict)
            or any(type(row.get(k)) is not int or not 0 <= row[k] <= 50
                   for k in ("home_goals", "away_goals"))
            or not isinstance(row.get("match_id"), str)
            or not isinstance(row.get("date"), str)):
        raise ValueError("invalid_prior_completed_score_for_goals_baseline")
    return {**row, "home_xg": float(row["home_goals"]),
            "away_xg": float(row["away_goals"])}


def estimate_prior_goals_only(history, target, cfg):
    """Use exactly the xG baseline estimator on a *separate* goals view.

    Any source or split insufficiency blocks the candidate. Same match
    coverage is enforced upstream, never rescued with an invented league
    mean or an after-the-fact current fixture outcome.
    """
    result = _estimate_prior_xg(history, target, cfg)
    if result["status"] != "ESTIMATED":
        return result
    return {**result, "original_measurement_used": "PRIOR_90MIN_GOALS",
            "xg_measurement_used": False,
            "not_an_observed_xg_estimate": True,
            "market_inputs_used": False,
            "production_ready": False}


def blend_equal_goal_means(xg_estimate, goals_estimate):
    """Predeclared fixed arithmetic mean of TWO independently computed rates."""
    if (not isinstance(xg_estimate, dict) or
            not isinstance(goals_estimate, dict) or
            xg_estimate.get("status") != "ESTIMATED" or
            goals_estimate.get("status") != "ESTIMATED"):
        return {"status": "BLOCKED",
                "issues": ["both_independent_prior_models_required"]}
    means = []
    for k in ("home", "away"):
        xg, goal = xg_estimate.get(k), goals_estimate.get(k)
        if any(type(v) not in (float, int) or not math.isfinite(v)
               or not 0 <= v <= 8 for v in (xg, goal)):
            return {"status": "BLOCKED",
                    "issues": ["invalid_blend_forecast_means"]}
        means.append((xg + goal) / 2)
    h, a = means
    return {
        "status": "ESTIMATED", "home": h, "away": a,
        "structural": from_score_matrix(score_matrix(h, a, max_goals=30)),
        "original_measurement_used": "FIXED_0_5_XG_0_5_PRIOR_90MIN_GOALS",
        "coefficients_fitted": False,
        "same_fixture_rates_not_averaged_as_probabilities": True,
        "source_clocks_verified": False,
        "market_inputs_used": False,
        "production_ready": False,
    }
