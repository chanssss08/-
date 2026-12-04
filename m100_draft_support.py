"""Independently computed score-matrix support for caller-authored M100 drafts.

Descriptive probability mass only: NOT calibrated betting advice, odds, ROI or
an invitation to tune a model on post-match observations.
"""
from __future__ import annotations

import math

from m100_score_dependence import validate_matrix
from scripts.audit_conversation_reviews import audit_selection_consistency, settle

SIDES = ("H", "D", "A")
OUTCOMES = ("WIN", "HALF_WIN", "PUSH", "HALF_LOSS", "LOSS")


def _summary(masses):
    """Five-way distribution; half outcomes remain separate from full wins."""
    return {k: round(masses[k], 8) for k in OUTCOMES}


def project_draft_support(matrix, draft):
    """Project selected events onto exactly the model's 31x31 score matrix.

    Caller-provided picks are never produced by the model. A coherent draft
    may still have poor predictive support and vice versa. No thresholds
    for betting recommendations are inferred from these uncalibrated values.
    """
    if not isinstance(draft, dict):
        raise ValueError("draft must be an object")
    consistency = audit_selection_consistency(
        draft.get("primary_1x2"), draft.get("asian_handicap"),
        draft.get("totals"), draft.get("score_picks"))
    validate_matrix(matrix)
    pick = draft["primary_1x2"]
    ah, totals = draft.get("asian_handicap"), draft.get("totals")
    score_picks = draft.get("score_picks") or []
    if len(score_picks) != len(set(score_picks)):
        raise ValueError("duplicate score scenarios")
    parsed_scores = {tuple(map(int, s.split("-"))) for s in score_picks}
    selected = {"primary_1x2": 0.0, "joint_positive_settlement": 0.0,
                "score_scenarios": 0.0}
    one_x_two = {k: 0.0 for k in SIDES}
    grades = {key: {out: 0.0 for out in OUTCOMES}
              for key in ("asian_handicap", "totals") if draft.get(key) is not None}
    for h, row in enumerate(matrix):
        for a, prob in enumerate(row):
            if prob == 0:
                continue
            actual = "H" if h > a else "A" if h < a else "D"
            one_x_two[actual] += prob
            if actual == pick:
                selected["primary_1x2"] += prob
            if (h, a) in parsed_scores:
                selected["score_scenarios"] += prob
            favorable = actual == pick
            for key, market in (("asian_handicap", "asian_handicap"), ("totals", "totals")):
                obj = ah if key == "asian_handicap" else totals
                if obj is None:
                    continue
                grade = settle(market, obj["side"], obj["line"], h, a)
                grades[key][grade] += prob
                favorable = favorable and grade in ("WIN", "HALF_WIN")
            if favorable:
                selected["joint_positive_settlement"] += prob
    if abs(math.fsum(one_x_two.values()) - 1) > 1e-6:
        raise ValueError("score matrix does not conserve probability mass")
    markets = {}
    for key, amounts in grades.items():
        if abs(math.fsum(amounts.values()) - 1) > 1e-6:
            raise ValueError("settlement probability mass does not sum to one")
        markets[key] = {"settlement_mass": _summary(amounts),
                        "any_positive_settlement_mass": round(
                            amounts["WIN"] + amounts["HALF_WIN"], 8)}
    return {
        "status": "RESEARCH_SUPPORT_AUDITED",
        "market_odds_used": False,
        "selection_source": "CALLER_UNVERIFIED",
        "production_ready": False,
        "recommendation_authorized": False,
        "calibrated_support": False,
        "weights_modified": False,
        "logical_consistency": consistency,
        "model_1x2_probabilities": {k: round(one_x_two[k], 8) for k in SIDES},
        "selected_primary_1x2_mass": round(selected["primary_1x2"], 8),
        "selected_joint_positive_mass": round(selected["joint_positive_settlement"], 8),
        "proposed_scores_total_mass": round(selected["score_scenarios"], 8)
            if score_picks else None,
        "markets": markets,
        "interpretation": ("Distribution support is diagnostic model-implied "
                           "mass only. It is not validated, and cannot authorize "
                           "odds value, confidence or a selection.")
    }
