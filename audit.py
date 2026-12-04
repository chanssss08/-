"""Strict structural audit helpers for M99 match/result records.

This checks schema and identity integrity only; it does not certify source truth.
"""
from __future__ import annotations
from typing import Any

OUTCOMES = {"H", "D", "A"}

def audit(data: Any) -> dict:
    errors = []
    warnings = []
    if not isinstance(data, list):
        return {"records": 0, "valid": False, "errors": ["input_must_be_a_list"], "warnings": []}
    seen = set()
    valid_rows = 0
    for i, row in enumerate(data):
        if not isinstance(row, dict):
            errors.append(f"row_{i}:not_object")
            continue
        mid = row.get("match_id")
        if not isinstance(mid, str) or not mid.strip():
            errors.append(f"row_{i}:missing_match_id")
        elif mid in seen:
            errors.append(f"row_{i}:duplicate_match_id:{mid}")
        else:
            seen.add(mid)
        hg, ag = row.get("home_goals"), row.get("away_goals")
        if hg is not None or ag is not None:
            if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in (hg, ag)):
                errors.append(f"row_{i}:invalid_or_partial_score")
            else:
                valid_rows += 1
        else:
            warnings.append(f"row_{i}:score_missing")
        if row.get("actual") in OUTCOMES and row.get("predicted_at_utc") and row.get("kickoff_utc"):
            # The full temporal audit parses timezone-aware timestamps; this basic audit flags presence only.
            warnings.append(f"row_{i}:temporal_provenance_requires_dedicated_audit")
    return {"records": len(data), "unique_match_ids": len(seen), "scored_rows": valid_rows,
            "valid": not errors, "errors": errors, "warnings": warnings,
            "scope": "schema_integrity_only_not_source_verification"}
