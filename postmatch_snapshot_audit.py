"""Fail-closed frozen prematch prediction audit.

This module NEVER chooses the best among multiple predictions after kickoff.
It requires a single predeclared immutable freeze per match and refuses to score
records with unverified publication evidence. It does not change model weights.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json


def _time(value):
    if not isinstance(value, str):
        return None
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except ValueError:
        return None


def _sha256(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def audit_frozen_predictions(records, *, cutoff_utc):
    """Validate a predeclared batch; do not silently omit bad matches.

    Required record fields: match_id, kickoff_utc, frozen_at_utc,
    source_verified_at_utc, source_body_sha256, prediction, actual.
    Prediction has only `direction` (H/D/A); actual only H/D/A.
    The evidence hash is a declared integrity binding, NOT source authentication.
    An external evidence verifier must independently attest these declarations.
    """
    cutoff = _time(cutoff_utc)
    if cutoff is None or not isinstance(records, list) or not records:
        return {"status": "BLOCKED", "issues": ["invalid_cutoff_or_empty_batch"],
                "scored_matches": 0, "accuracy": None}
    seen = set()
    issues = []
    clean = []
    for i, record in enumerate(records):
        if not isinstance(record, dict):
            issues.append({"index": i, "reason": "invalid_record"})
            continue
        mid = record.get("match_id")
        start = _time(record.get("kickoff_utc"))
        frozen = _time(record.get("frozen_at_utc"))
        verified = _time(record.get("source_verified_at_utc"))
        sha = record.get("source_body_sha256")
        prediction = record.get("prediction")
        actual = record.get("actual")
        reason = None
        if not isinstance(mid, str) or not mid.strip() or mid in seen:
            reason = "missing_or_duplicate_match_id"
        elif not all((start, frozen, verified)) or not frozen < start or not verified <= frozen:
            reason = "not_proven_prematch_freeze"
        elif frozen > cutoff or start > cutoff:
            reason = "cutoff_precedes_record_or_match"
        elif not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            reason = "missing_evidence_hash"
        elif not isinstance(prediction, dict) or set(prediction) != {"direction"} or prediction["direction"] not in ("H", "D", "A"):
            reason = "invalid_prediction_or_target_leakage"
        elif actual not in ("H", "D", "A"):
            reason = "missing_actual"
        if reason:
            issues.append({"index": i, "reason": reason})
            continue
        seen.add(mid)
        clean.append({"match_id": mid, "direction": prediction["direction"], "actual": actual,
                      "frozen_at_utc": frozen.isoformat(), "evidence_sha256": sha})
    if issues:
        return {"status": "BLOCKED", "issues": issues, "scored_matches": 0,
                "accuracy": None, "production_ready": False}
    hits = sum(r["direction"] == r["actual"] for r in clean)
    # A count-based draw confusion audit is NOT a draw probability calibration.
    draw_actual = sum(r["actual"] == "D" for r in clean)
    draw_predicted = sum(r["direction"] == "D" for r in clean)
    draw_correct = sum(r["direction"] == "D" and r["actual"] == "D" for r in clean)
    draw_choice_diagnostics = {
        "actual_draws": draw_actual,
        "predicted_draws": draw_predicted,
        "correct_draws": draw_correct,
        "missed_draws": draw_actual - draw_correct,
        "false_draw_choices": draw_predicted - draw_correct,
        "draw_recall": draw_correct / draw_actual if draw_actual else None,
        "draw_precision": draw_correct / draw_predicted if draw_predicted else None,
        "probability_calibration_assessed": False,
        "diagnostic_only": True,
    }
    return {"status": "UNVERIFIED_RESEARCH_SCORE", "scored_matches": len(clean),
            "correct": hits, "accuracy": hits / len(clean),
            "draw_choice_diagnostics": draw_choice_diagnostics,
            "snapshot_sha256": _sha256(clean), "production_ready": False,
            "independent_source_authentication": False,
            "warning": "Declared freeze and hash only; requires independent evidence attestation and untouched temporal holdout."}
