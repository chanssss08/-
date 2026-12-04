"""M100 forecast presentation guard: diagnostic probabilities are NOT confidence.

The module has no independently authenticated live calibration. A plausible
top 1X2 probability cannot be advertised as a high-confidence direction or
market value, even when its class margin is large. This guard does not change
model coefficients, prices, predictions or the existing NO_CALL.
"""
from __future__ import annotations

import math

OUTCOMES = ("H", "D", "A")


def audit_forecast_confidence(research, *, verified_live_calibration=None):
    """Return no-call display metadata, preserving evidence and probability shape.

    Deliberately no knob to supply historical diagnostics as live certification.
    The optional parameter is retained solely to flag attempts at overriding
    the closed production gate; a supplied value cannot open it.
    """
    out = {
        "status": "INSUFFICIENT_VALIDATED_LIVE_PERFORMANCE",
        "confidence_level": "UNVALIDATED",
        "model_top_choice_only": None,
        "model_top_choice_probability": None,
        "model_top_vs_runner_up_margin": None,
        "score_or_handicap_recommendation_authorized": False,
        "success_rate_certified": False,
        "recorded_forecast_accuracy": None,
        "production_ready": False,
        "direction": "NO_CALL",
        "warnings": [
            "Historical calendar-replay accuracy is not a verified frozen live forecast accuracy.",
            "A highest-probability outcome is not a confidence-certified recommendation.",
            "No verified multi-bookmaker market edge or untouched calibration has been established."
        ],
    }
    if verified_live_calibration is not None:
        out["warnings"].append("Caller-supplied calibration claims cannot bypass the release gate.")
    if not isinstance(research, dict) or research.get("status") != "RESEARCH_FORECAST":
        out["status"] = "RESEARCH_FORECAST_UNAVAILABLE"
        return out
    p = research.get("probabilities")
    if (not isinstance(p, dict) or set(p) != set(OUTCOMES)
        or any(type(p[x]) not in (float, int) or not math.isfinite(p[x]) or not 0 <= p[x] <= 1 for x in OUTCOMES)
        or abs(math.fsum(p[x] for x in OUTCOMES) - 1.0) > 2e-6):
        out["status"] = "MALFORMED_RESEARCH_PROBABILITIES"
        return out
    sorted_outcomes = sorted(OUTCOMES, key=lambda k: (-p[k], OUTCOMES.index(k)))
    top, runner = sorted_outcomes[:2]
    out["model_top_choice_only"] = top
    out["model_top_choice_probability"] = round(p[top], 8)
    out["model_top_vs_runner_up_margin"] = round(p[top] - p[runner], 8)
    if research.get("external_provenance_authenticated") is not True:
        out["warnings"].append("Historical feature publication timing and publisher identity remain unverified.")
    return out
