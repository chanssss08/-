"""Auditable retrospective score/OU/BTTS proper scores, NEVER live ROI.

Uses a single validated 31x31 goal matrix and a verified final score. All
prices/lineups are intentionally absent. Fixture time eligibility is the
caller benchmark's duty; this helper certifies no source provenance.
"""
from __future__ import annotations

import math
import hashlib
import json

from m100_score_dependence import validate_matrix


def grade_score_matrix(matrix, home_goals, away_goals):
    validate_matrix(matrix)
    if (type(home_goals) is not int or type(away_goals) is not int
            or not 0 <= home_goals <= 50 or not 0 <= away_goals <= 50):
        raise ValueError("invalid_actual_90min_score")
    score_prob = (matrix[home_goals][away_goals]
                  if home_goals <= 30 and away_goals <= 30 else 0.0)
    score_prob = max(score_prob, 1e-15)  # bounded log-score floor, not a market price
    over25 = math.fsum(p for h, row in enumerate(matrix)
                       for a, p in enumerate(row) if h + a > 2)
    over35 = math.fsum(p for h, row in enumerate(matrix)
                       for a, p in enumerate(row) if h + a > 3)
    btts = math.fsum(p for h, row in enumerate(matrix)
                     for a, p in enumerate(row) if h and a)
    draw = math.fsum(matrix[i][i] for i in range(31))
    return {
        "scoreline_log_loss": -math.log(score_prob),
        "over_2_5_brier": (over25 - int(home_goals + away_goals > 2)) ** 2,
        "over_3_5_brier": (over35 - int(home_goals + away_goals > 3)) ** 2,
        "btts_brier": (btts - int(home_goals > 0 and away_goals > 0)) ** 2,
        "predicted_draw_probability": draw,
        "observed_draw": int(home_goals == away_goals),
    }


def summarize_score_grades(cases, variant):
    if not cases:
        return None
    grades = [case["multimarket"][variant] for case in cases]
    n = len(grades)
    fields = tuple(grades[0])
    if any(tuple(g) != fields for g in grades):
        raise ValueError("inconsistent_multimarket_metrics")
    # Identity-aware aggregate: a denominator is not a matched fixture cohort.
    identities = [(case.get("date"), case.get("match_id")) for case in cases]
    present = [all(isinstance(x, str) and x.strip() for x in pair)
               for pair in identities]
    if any(present) and not all(present):
        raise ValueError("partial_fixture_identity_in_multimarket_scorecard")
    if not all(present) and any(pair != (None, None) for pair in identities):
        raise ValueError("invalid_fixture_identity_in_multimarket_scorecard")
    if all(present):
        if len(set(identities)) != n:
            raise ValueError("duplicate_fixture_in_multimarket_scorecard")
        fingerprint = hashlib.sha256(json.dumps(
            sorted(identities), separators=(",", ":"),
            ensure_ascii=False).encode("utf-8")).hexdigest()
    else:
        fingerprint = None
    return {"matches": n, "fixture_identity_sha256": fingerprint,
            **{k: round(math.fsum(g[k] for g in grades) / n, 6)
               for k in fields}}


PROPER_SCORE_FIELDS = ("scoreline_log_loss", "over_2_5_brier",
                       "over_3_5_brier", "btts_brier")
OPTIONAL_ASIAN_PROPER_FIELDS = (
    "asian_home_minus_1_brier", "asian_home_minus_0_25_brier",
    "asian_home_plus_0_25_brier", "asian_home_plus_1_brier",
)


def compare_multimarket_scorecards(scorecards, reference):
    """Expose tradeoffs rather than calling a 1X2-only gain universal improvement.

    This is descriptive retrospective evidence and never a promotion gate:
    fixture provenance and independent prospective validity remain unchecked.
    """
    if (not isinstance(scorecards, dict) or reference not in scorecards
            or not isinstance(scorecards[reference], dict)):
        raise ValueError("invalid_reference_scorecard")
    baseline = scorecards[reference]
    # Optional Asian proper scores MUST enter the broad-improvement criterion
    # if any candidate reports them. Never claim universal score quality when
    # the distribution improved over/under but deteriorated on handicap.
    has_asian = any(
        any(key in card for key in OPTIONAL_ASIAN_PROPER_FIELDS)
        for card in scorecards.values() if isinstance(card, dict))
    if has_asian and any(
            not isinstance(card, dict)
            or any(key not in card for key in OPTIONAL_ASIAN_PROPER_FIELDS)
            for card in scorecards.values()):
        raise ValueError("partial_asian_proper_scorecards")
    compared_fields = (PROPER_SCORE_FIELDS + OPTIONAL_ASIAN_PROPER_FIELDS
                       if has_asian else PROPER_SCORE_FIELDS)
    if any(type(baseline.get(k)) not in (int, float)
           or not math.isfinite(baseline[k]) for k in compared_fields):
        raise ValueError("invalid_reference_multimarket_metrics")
    out = {}
    reference_digest = baseline.get("fixture_identity_sha256")
    if reference_digest is not None and (
            not isinstance(reference_digest, str)
            or len(reference_digest) != 64
            or any(c not in "0123456789abcdef" for c in reference_digest)):
        raise ValueError("invalid_reference_fixture_digest")
    for variant, card in scorecards.items():
        if type(card) is not dict or card.get("matches") != baseline.get("matches"):
            raise ValueError("unpaired_multimarket_scorecards")
        if any(type(card.get(k)) not in (int, float)
               or not math.isfinite(card[k]) for k in compared_fields):
            raise ValueError("invalid_candidate_multimarket_metrics")
        digest = card.get("fixture_identity_sha256")
        if (reference_digest is not None or digest is not None) and (
                reference_digest is None or digest != reference_digest):
            raise ValueError("different_fixture_identities_in_multimarket_comparison")
        identity_verified = reference_digest is not None
        delta = {k: round(card[k] - baseline[k], 6) for k in compared_fields}
        better = [k for k in compared_fields if delta[k] < 0]
        worse = [k for k in compared_fields if delta[k] > 0]
        out[variant] = {
            "reference_variant": reference,
            "paired_fixture_count": card["matches"],
            "candidate_minus_reference": delta,
            "improved_proper_scores": better,
            "worsened_proper_scores": worse,
            "research_broad_multimarket_improvement": (
                identity_verified and len(better) == len(compared_fields)),
            "asian_proper_scores_included": has_asian,
            "fixture_identity_matched": identity_verified,
            "fixture_identity_sha256": reference_digest if identity_verified else None,
            "production_promotion_authorized": False,
            "independent_holdout_verified": False,
        }
    return out
