"""Opt-in low-score dependence for M100 research; no market or lineup inputs.

Dixon-Coles 0/1-goal corner correction. Fixed rho=-0.12 is an inspected
retrospective research setting, never authenticated forward calibration.
"""
from __future__ import annotations

import math
from model import score_matrix

RHO = -0.12
VARIANT = "time_decay_pooled_dc"


def validate_matrix(matrix):
    """Validate only a complete 0..30 integer score probability matrix."""
    if not isinstance(matrix, list) or len(matrix) != 31:
        raise ValueError("invalid_score_matrix_shape")
    if any(not isinstance(row, list) or len(row) != 31 for row in matrix):
        raise ValueError("invalid_score_matrix_shape")
    if any(type(p) not in (float, int) or not math.isfinite(p) or p < 0
           for row in matrix for p in row):
        raise ValueError("invalid_score_matrix_values")
    if not math.isclose(math.fsum(p for row in matrix for p in row), 1.0,
                        rel_tol=0.0, abs_tol=1e-10):
        raise ValueError("score_matrix_mass_not_one")
    return matrix


def research_score_matrix(home_mean, away_mean, *, variant="baseline"):
    """Unified research matrix for 1X2, scorelines, totals and quarter lines."""
    original = score_matrix(home_mean, away_mean, max_goals=30)
    if variant != VARIANT:
        return original
    h, a = float(home_mean), float(away_mean)
    matrix = [row.copy() for row in original]
    multipliers = {
        (0, 0): 1.0 - RHO * h * a,
        (0, 1): 1.0 + RHO * h,
        (1, 0): 1.0 + RHO * a,
        (1, 1): 1.0 - RHO,
    }
    if any(not math.isfinite(v) or v < 0 for v in multipliers.values()):
        raise ValueError("invalid_low_score_dependence_factor")
    for (i, j), factor in multipliers.items():
        matrix[i][j] *= factor
    mass = math.fsum(p for row in matrix for p in row)
    if not math.isfinite(mass) or mass <= 0:
        raise ValueError("invalid_correlated_score_mass")
    matrix = [[p / mass for p in row] for row in matrix]
    return validate_matrix(matrix)
