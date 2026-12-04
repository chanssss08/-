"""Leakage-safe training-row preparation; this module does not invent learned weights."""
from __future__ import annotations
from datetime import datetime
from typing import Any

OUTCOMES = {"H", "D", "A"}
RESULT_KEYS = {"actual", "home_goals", "away_goals", "result", "score", "final_score"}

def _time(value: Any):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else None
    except ValueError:
        return None

def build_dataset(records: list[dict[str, Any]]) -> dict:
    accepted, rejected = [], []
    seen = set()
    for i, row in enumerate(records):
        reasons = []
        if not isinstance(row, dict):
            rejected.append({"index": i, "reasons": ["row_not_object"]})
            continue
        mid = row.get("match_id")
        if not isinstance(mid, str) or not mid.strip() or mid in seen:
            reasons.append("missing_or_duplicate_match_id")
        else:
            seen.add(mid)
        kickoff = _time(row.get("kickoff_utc"))
        captured = _time(row.get("features_captured_at_utc"))
        if kickoff is None or captured is None:
            reasons.append("timezone_aware_feature_and_kickoff_timestamps_required")
        elif captured >= kickoff:
            reasons.append("feature_snapshot_not_before_kickoff")
        if any(k in row for k in RESULT_KEYS):
            reasons.append("post_match_outcome_must_not_be_a_model_feature")
        features = row.get("features")
        if not isinstance(features, dict) or not features:
            reasons.append("feature_object_missing")
        if reasons:
            rejected.append({"index": i, "match_id": mid if isinstance(mid, str) else None, "reasons": reasons})
        else:
            accepted.append({"match_id": mid, "kickoff_utc": row["kickoff_utc"],
                             "features_captured_at_utc": row["features_captured_at_utc"],
                             "features": dict(features)})
    accepted.sort(key=lambda r: (r["kickoff_utc"], r["match_id"]))
    return {"status": "READY_FOR_SEPARATE_LABEL_JOIN" if accepted else "BLOCKED_NO_LEAKAGE_SAFE_ROWS",
            "accepted_count": len(accepted), "rejected_count": len(rejected),
            "rows": accepted, "rejected": rejected,
            "learned_weights": None,
            "note": "This prepares pre-match feature rows only. Labels must be joined separately after prediction freezing; no model weights are trained here."}
