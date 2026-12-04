"""Fail-closed temporal provenance gate for optional rolling xG diagnostics.

This does not transform historical match xG into a verified pre-match forecast.
"""
from datetime import datetime, timezone
from math import isfinite


def _timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt.astimezone(timezone.utc)


def audit_rolling_xg(match):
    """Return a diagnostic only when evidence was recorded strictly before kickoff."""
    if not isinstance(match, dict) or "rolling_xg" not in match:
        return {"status": "NOT_SUPPLIED", "prediction_adjustment_applied": False}
    xg = match["rolling_xg"]
    if not isinstance(xg, dict):
        return {"status": "BLOCKED", "reason": "invalid_rolling_xg_object", "prediction_adjustment_applied": False}
    kickoff = _timestamp(match.get("kickoff_utc"))
    available = _timestamp(xg.get("available_at_utc"))
    if kickoff is None or available is None or available >= kickoff:
        return {"status": "BLOCKED", "reason": "missing_or_nonprematch_timestamp", "prediction_adjustment_applied": False}
    if not isinstance(xg.get("source"), str) or not xg["source"].strip():
        return {"status": "BLOCKED", "reason": "missing_source", "prediction_adjustment_applied": False}
    values = [xg.get("home"), xg.get("away")]
    if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not isfinite(v) or not 0 <= v <= 8 for v in values):
        return {"status": "BLOCKED", "reason": "invalid_xg_values", "prediction_adjustment_applied": False}
    return {"status": "PREMATCH_TIMESTAMP_CONTRACT_PASSED",
            "source": xg["source"], "home": float(values[0]), "away": float(values[1]),
            "prediction_adjustment_applied": False,
            "warning": "Timestamp and schema checks are not independent source attestation or model validation."}
