"""Opt-in draw log-odds research challenger using one coherent score matrix.

No source authentication, calibration certification or market recommendation.
The default M100 forecast is unchanged.
"""
from __future__ import annotations

import math

SIDES = ("H", "D", "A")
MAX_SHIFT = 1.5


def _shift(value):
    if type(value) not in (float, int) or not math.isfinite(value) or abs(value) > MAX_SHIFT:
        raise ValueError("draw_shift_must_be_finite_within_research_bounds")
    return float(value)


def reweight_draw_probabilities(probabilities, log_odds_shift):
    """Multiply only the draw mass by exp(shift); conserve relative H/A odds.

    Research only. For score, totals and Asian lines, use the matrix variant
    below: transforming only 1X2 would violate joint-market coherence.
    """
    shift = _shift(log_odds_shift)
    if (not isinstance(probabilities, dict) or set(probabilities) != set(SIDES)
            or any(type(probabilities[k]) not in (int, float) or
                   not math.isfinite(probabilities[k]) or
                   not 0 <= probabilities[k] <= 1 for k in SIDES)):
        raise ValueError("invalid_research_1x2_probabilities")
    mass = math.fsum(probabilities[k] for k in SIDES)
    if abs(mass - 1.0) > 2e-6:
        raise ValueError("unconserved_original_1x2_mass")
    original = {k: probabilities[k] / mass for k in SIDES}
    scaled = {k: original[k] * (math.exp(shift) if k == "D" else 1.0)
              for k in SIDES}
    normalizer = math.fsum(scaled.values())
    return {k: scaled[k] / normalizer for k in SIDES}


def reweight_draw_matrix(matrix, log_odds_shift):
    """Reweight every h==a score, not 1X2 alone; keep all markets coherent."""
    from m100_score_dependence import validate_matrix
    shift = _shift(log_odds_shift)
    validate_matrix(matrix)
    if shift == 0.0:
        return [row.copy() for row in matrix]
    factor = math.exp(shift)
    changed = [[prob * (factor if h == a else 1.0)
                for a, prob in enumerate(row)] for h, row in enumerate(matrix)]
    total = math.fsum(prob for row in changed for prob in row)
    return validate_matrix([[prob / total for prob in row] for row in changed])
