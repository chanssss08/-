"""Bind every eligible M100 historical xG row to preserved source JSON bytes.

This layer checks declared source hashes, fixture identities, xG JSON pointers,
and capture chronology. It cannot independently authenticate remote providers,
capture clocks, or external historical availability. All outputs are research-only.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date

from market_validation.common import _instant
from prematch_evidence_integrity import audit_archived_evidence


FIELDS = ("home_xg", "away_xg")


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def audit_historical_xg_archives(history, eligible_history_ids, archives_by_match, *,
                                 target_kickoff_utc, analysis_at_utc,
                                 max_age_seconds=86400):
    """Audit only the full history that contributes to the M100 league baseline.

    Each archive maps match ID -> {captures, raw_bodies}. For each historical row,
    two captures (home_xg and away_xg) bind to its declared source URL and hash.
    Captures must be archived no later than the row's declared available_at_utc.
    Including both fixture ID and xG value in exact bytes guards against wrong
    fixtures and fabricated hashes that do not match those archived bytes.
    """
    result = {"status": "BLOCKED", "eligible": False, "production_ready": False,
              "source_authenticated": False, "timestamp_authenticated": False,
              "upstream_independence_authenticated": False,
              "audited_match_count": 0, "issues": []}
    kickoff, cutoff = _instant(target_kickoff_utc), _instant(analysis_at_utc)
    if (kickoff is None or cutoff is None or cutoff >= kickoff
            or type(max_age_seconds) is not int or max_age_seconds <= 0
            or not isinstance(history, list) or not history
            or not isinstance(eligible_history_ids, list) or not eligible_history_ids
            or not all(isinstance(x, str) and bool(x.strip()) for x in eligible_history_ids)
            or len(set(eligible_history_ids)) != len(eligible_history_ids)
            or not isinstance(archives_by_match, dict)):
        result["issues"].append("invalid_history_archive_inputs")
        return result

    wanted = set(eligible_history_ids)
    if set(archives_by_match) != wanted:
        result["issues"].append({"reason": "archive_match_id_set_mismatch",
                                 "missing": sorted(wanted - set(archives_by_match)),
                                 "unexpected": sorted(set(archives_by_match) - wanted)})
        return result

    rows = {}
    for row in history:
        if isinstance(row, dict) and row.get("match_id") in wanted:
            mid = row["match_id"]
            if mid in rows:
                result["issues"].append({"match_id": mid, "reason": "duplicate_history_id"})
            rows[mid] = row
    if set(rows) != wanted or result["issues"]:
        result["issues"].append("missing_or_duplicate_history_rows")
        return result

    verified = []
    for mid in sorted(wanted):
        row = rows[mid]
        archive = archives_by_match[mid]
        reasons = []
        available = _instant(row.get("available_at_utc"))
        try:
            match_day = date.fromisoformat(row["date"])
        except (ValueError, KeyError, TypeError):
            match_day = None
        if available is None or available > cutoff or match_day is None:
            reasons.append("invalid_or_late_historical_availability")
        if not isinstance(archive, dict) or not isinstance(archive.get("captures"), list):
            result["issues"].append({"match_id": mid, "reasons": ["missing_archived_captures"]})
            continue
        captures = archive["captures"]
        fields = [cap.get("measurement_field") if isinstance(cap, dict) else None for cap in captures]
        if len(captures) != 2 or set(fields) != set(FIELDS):
            reasons.append("require_one_capture_per_xg_field")
        for cap in captures:
            if not isinstance(cap, dict):
                reasons.append("invalid_xg_capture")
                continue
            field = cap.get("measurement_field")
            if field not in FIELDS:
                reasons.append("unexpected_xg_field")
                continue
            value = row.get(field)
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or isinstance(cap.get("expected_value"), bool)
                    or type(cap.get("expected_value")) not in (int, float)
                    or not math.isfinite(cap["expected_value"])
                    or cap["expected_value"] != value):
                reasons.append("historical_xg_value_mismatch")
            if (cap.get("source_url") != row.get("source_url")
                    or cap.get("source_body_sha256") != row.get("source_body_sha256")):
                reasons.append("historical_source_binding_mismatch")
            capture_time = _instant(cap.get("observed_at_utc"))
            if match_day is None or capture_time is None or capture_time.date() < match_day:
                reasons.append("capture_precedes_historical_match_date")
        if not reasons:
            audit = audit_archived_evidence(
                captures, raw_bodies=archive.get("raw_bodies"), match_id=mid,
                kickoff_utc=target_kickoff_utc, analysis_at_utc=row["available_at_utc"],
                max_age_seconds=max_age_seconds)
            if not audit["eligible"]:
                reasons.append({"reason": "archive_byte_audit_failed", "details": audit["issues"]})
        if reasons:
            result["issues"].append({"match_id": mid, "reasons": reasons})
        else:
            verified.append({"match_id": mid, "source_body_sha256": row["source_body_sha256"],
                             "archive_manifest_sha256": audit["archive_manifest_sha256"]})
    if result["issues"]:
        return result
    result.update(status="HISTORICAL_XG_BYTES_BOUND_UNAUTHENTICATED", eligible=True,
                  audited_match_count=len(verified),
                  historical_evidence_manifest_sha256=_digest(verified),
                  warning="Archived bytes bound to declared historical rows; remote source identity and archive timestamps are NOT authenticated.")
    return result
