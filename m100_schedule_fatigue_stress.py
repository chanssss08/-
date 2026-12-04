"""Optional M100 rest/fatigue counterfactuals based on existing schedule audit.

Only PREDECLARED one-factor 5%/10% xG stresses. A short observed interval is
not an empirically measured fatigue effect, and partial schedule coverage
cannot prove a side was fresh. Never feed this output back into model weights.
"""
from __future__ import annotations

import math

from model import from_score_matrix
from m100_score_dependence import research_score_matrix
from m100_research_line_projection import market_free_line_projection

DOWNSHIFTS = (0.05, 0.10)
MAX_MEAN = 8.0


def _mean(value):
    if (type(value) not in (float, int) or not math.isfinite(value)
            or not 0 <= value <= MAX_MEAN):
        raise ValueError("missing_or_invalid_independent_goal_forecast")
    return float(value)


def _hypothesis_matrix(home, away, variant):
    matrix = research_score_matrix(home, away, variant=variant)
    rates = from_score_matrix(matrix)["probabilities"]
    over25 = math.fsum(p for h, row in enumerate(matrix)
                       for a, p in enumerate(row) if h + a > 2)
    over35 = math.fsum(p for h, row in enumerate(matrix)
                       for a, p in enumerate(row) if h + a > 3)
    btts = math.fsum(p for h, row in enumerate(matrix)
                     for a, p in enumerate(row) if h > 0 and a > 0)
    sample = market_free_line_projection(
        home, away, total_lines=(2.5, 3.5),
        home_handicaps=(-0.25, 0.0, 0.25), matrix_override=matrix)
    return {
        "goal_means": {"home": home, "away": away},
        "probabilities_1x2": rates,
        "probabilities_events": {"over_2_5": round(over25, 8),
                                 "over_3_5": round(over35, 8),
                                 "both_score": round(btts, 8)},
        "theoretical_settlements": {
            "totals": sample["totals"],
            "home_handicap": sample["asian_handicap_home_line"]},
    }


def audit_fatigue_stress(schedule_audit, home_mean, away_mean, *, variant="baseline"):
    """Do not infer the effect size of rest; report one-variable hypotheticals.

    Input must come from the descriptive evidence-only schedule audit. Only a
    recorded, DECLARED EXACT completion within 72h activates a one-sided
    counterfactual; observed scoreboard capture alone does not establish it.
    An archive hash is a declaration, never authenticated publisher identity.
    """
    result = {
        "status": "INSUFFICIENT_SCHEDULE_EVIDENCE_FOR_REST_STRESS",
        "scenarios": {}, "hypothesis_labels": [], "rest_evidence_sides": [],
        "probabilities_replaced": False, "model_weights_modified": False,
        "source_authenticated": False, "complete_schedule_coverage_verified": False,
        "fatigue_coefficient_fitted": False, "lineups_used": False,
        "market_odds_used": False, "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }
    h, a = _mean(home_mean), _mean(away_mean)
    if not isinstance(variant, str) or not variant.strip() or len(variant) > 80:
        raise ValueError("invalid_research_goal_variant")
    if not isinstance(schedule_audit, dict):
        return result
    expected = (
        schedule_audit.get("status") == "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE"
        and schedule_audit.get("issues") == []
        and schedule_audit.get("source_authentication_verified") is False
        and schedule_audit.get("complete_schedule_coverage_verified") is False
        and schedule_audit.get("rest_or_congestion_weight_applied") is False
        and schedule_audit.get("probability_adjustment_applied") is False
    )
    if not expected:
        return result
    eligible = []
    for side in ("home", "away"):
        entry = schedule_audit.get(side)
        if not isinstance(entry, dict):
            return result
        rest = entry.get("rest_hours_since_last_known_full_time")
        seconds = entry.get("rest_seconds_since_last_known_full_time")
        semantics = entry.get("latest_finish_evidence_semantics")
        if not (isinstance(entry.get("team_id"), str)
                and entry["team_id"].strip()
                and semantics in ("DECLARED_EXACT_FINISH",
                                  "FULL_TIME_OBSERVED_BY_RECEIPT_ONLY",
                                  "NO_PRIOR_MATCH_OBSERVED")
                and type(entry.get("short_rest_under_72h_evaluable")) is bool
                and type(entry.get("short_rest_under_72h_observed")) is bool):
            return result
        if rest is not None and (type(rest) not in (float, int)
                                 or not math.isfinite(rest) or rest < 0):
            return result
        if seconds is not None and (type(seconds) not in (float, int)
                                    or not math.isfinite(seconds) or seconds < 0):
            return result
        # The rounded display hours are not proof of a strict boundary.
        # Require the exact clock supplied by the validated schedule audit
        # and reject internally contradictory schedule evidence.
        if semantics == "DECLARED_EXACT_FINISH":
            if (rest is None or seconds is None or
                    not math.isclose(rest, round(seconds / 3600, 2),
                                     rel_tol=0, abs_tol=1e-9)):
                return result
        elif rest is not None or seconds is not None:
            return result
        is_short = seconds is not None and seconds < 72 * 3600
        if (entry["short_rest_under_72h_evaluable"] != (seconds is not None)
                or entry["short_rest_under_72h_observed"] != is_short):
            return result
        if semantics == "DECLARED_EXACT_FINISH" and is_short:
            eligible.append(side)
    if not eligible:
        return result
    scenarios = {"baseline": _hypothesis_matrix(h, a, variant)}
    for side in eligible:
        for fraction in DOWNSHIFTS:
            level = int(fraction * 100)
            # Separate uncalibrated hypotheses: NEVER stack attack decline
            # with opposing defensive-leak rise (double count of same rest).
            if side == "home":
                attacks = (h * (1 - fraction), a)
                leaks = (h, a * (1 + fraction))
            else:
                attacks = (h, a * (1 - fraction))
                leaks = (h * (1 + fraction), a)
            scenarios[f"{side}_attack_minus_{level}pct"] = _hypothesis_matrix(*attacks, variant)
            scenarios[f"{side}_opponent_attack_plus_{level}pct"] = _hypothesis_matrix(*leaks, variant)
    result.update(
        status="UNFITTED_DECLARED_SHORT_REST_SENSITIVITY_RESEARCH_ONLY",
        original_research_variant=variant,
        rest_evidence_sides=eligible,
        scenarios=scenarios,
        hypothesis_labels=[k for k in scenarios if k != "baseline"],
        one_factor_at_a_time_not_stacked=True,
        rest_lt_72h_is_trigger_not_learned_effect=True,
        hypothetical_change_is_never_selected_for_prediction=True,
        interpretation=("Source-declared observed completed fixtures, NOT proven full cross-competition "
                        "history or calibrated fatigue. Changing one attack mean in isolation "
                        "tests sensitivity but does not establish the actual effect."),
    )
    return result
