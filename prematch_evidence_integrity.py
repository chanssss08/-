"""Offline raw-source integrity gate for prematch evidence.

Archived bytes and JSON-pointer values are checked against declarations, but
neither a declared clock time nor a source URL establishes independent provenance.
Never represent this audit as externally authenticated or production-ready.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

from market_validation.common import _instant, _http_url, _text
from postmatch_snapshot_audit import audit_frozen_predictions


def _json_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("nonfinite_json_constant")


def _at_pointer(document, pointer):
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError("invalid_json_pointer")
    value = document
    for component in pointer[1:].split("/"):
        if re.search(r"~(?![01])", component):
            raise ValueError("invalid_json_pointer_escape")
        component = component.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict):
            if component not in value:
                raise ValueError("missing_json_pointer")
            value = value[component]
        elif isinstance(value, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", component):
                raise ValueError("invalid_json_array_index")
            index = int(component)
            if index >= len(value):
                raise ValueError("missing_json_pointer")
            value = value[index]
        else:
            raise ValueError("json_pointer_not_traversable")
    return value


def _same_scalar(observed, expected):
    if type(observed) in (int, float) and type(expected) in (int, float):
        return math.isfinite(observed) and math.isfinite(expected) and observed == expected
    return type(observed) is type(expected) and observed == expected


def audit_archived_evidence(captures, *, raw_bodies, match_id, kickoff_utc,
                            analysis_at_utc, max_age_seconds=86400):
    """Bind claims to *retained JSON bytes* and declared pre-kickoff timestamps.

    captures: list with capture_id, match_id, source_url, source_body_sha256,
      observed_at_utc, retrieved_at_utc, archived_at_utc, json_pointer,
      expected_value, fixture_id_pointer, provider_id and upstream_group.
    raw_bodies: mapping capture_id -> exact archived UTF-8 JSON bytes.
    This offline routine does NOT fetch providers or authenticate archive clocks,
    provider identity, provider independence, or upstream fixture identity.
    """
    base = {"status": "BLOCKED", "eligible": False, "production_ready": False,
            "source_authenticated": False, "timestamp_authenticated": False,
            "upstream_independence_authenticated": False,
            "source_value_binding_scope": "JSON_POINTER_AND_ARCHIVED_BYTES_ONLY",
            "validated_captures": [], "issues": []}
    cutoff, kickoff = _instant(analysis_at_utc), _instant(kickoff_utc)
    if (not _text(match_id) or cutoff is None or kickoff is None or cutoff >= kickoff
            or type(max_age_seconds) is not int or max_age_seconds <= 0
            or not isinstance(captures, list) or not captures
            or not isinstance(raw_bodies, dict)):
        base["issues"].append("invalid_evidence_window_or_collection")
        return base
    seen = set()
    for index, row in enumerate(captures):
        reasons = []
        if not isinstance(row, dict):
            base["issues"].append({"index": index, "reason": "invalid_capture"})
            continue
        capture_id = row.get("capture_id")
        if not _text(capture_id) or capture_id in seen:
            reasons.append("missing_or_duplicate_capture_id")
        else:
            seen.add(capture_id)
        if row.get("match_id") != match_id:
            reasons.append("fixture_mismatch")
        if not all(_text(row.get(k)) for k in ("provider_id", "upstream_group")):
            reasons.append("missing_provider_declaration")
        url = row.get("source_url")
        if not _http_url(url) or not url.lower().startswith("https://"):
            reasons.append("https_source_url_required")
        observed = _instant(row.get("observed_at_utc"))
        retrieved = _instant(row.get("retrieved_at_utc"))
        archived = _instant(row.get("archived_at_utc"))
        if not all((observed, retrieved, archived)) or not (
                observed <= retrieved <= archived <= cutoff < kickoff):
            reasons.append("invalid_or_late_capture_times")
        elif (cutoff - observed).total_seconds() > max_age_seconds:
            reasons.append("stale_capture")
        digest = row.get("source_body_sha256")
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            reasons.append("invalid_source_sha256")
        raw = raw_bodies.get(capture_id) if _text(capture_id) else None
        if not isinstance(raw, bytes) or not raw:
            reasons.append("missing_exact_archived_bytes")
        else:
            if isinstance(digest, str) and hashlib.sha256(raw).hexdigest() != digest:
                reasons.append("source_body_hash_mismatch")
            try:
                document = json.loads(raw.decode("utf-8"),
                    object_pairs_hook=_unique_object, parse_constant=_reject_constant)
                raw_fixture_id = _at_pointer(document, row.get("fixture_id_pointer"))
                if type(raw_fixture_id) is not str or raw_fixture_id != match_id:
                    reasons.append("raw_fixture_id_mismatch")
                observed_value = _at_pointer(document, row.get("json_pointer"))
                expected = row.get("expected_value")
                if (not isinstance(expected, (str, int, float, bool))
                        or not _same_scalar(observed_value, expected)):
                    reasons.append("json_pointer_value_mismatch")
            except (ValueError, UnicodeDecodeError, TypeError, OverflowError, RecursionError):
                reasons.append("invalid_or_unbound_json_payload")
        if reasons:
            base["issues"].append({"index": index, "reasons": sorted(set(reasons))})
        else:
            base["validated_captures"].append({
                "capture_id": capture_id, "match_id": match_id,
                "source_body_sha256": digest,
                "provider_id": row["provider_id"],
                "declared_upstream_group": row["upstream_group"],
                "observed_at_utc": observed.isoformat(),
                "archived_at_utc": archived.isoformat()})
    if base["issues"]:
        base["validated_captures"] = []
        return base
    base.update(status="ARCHIVED_BYTES_BOUND_UNAUTHENTICATED", eligible=True,
                archive_manifest_sha256=_json_hash(base["validated_captures"]),
                warning="Retained bytes and declared value/times agree; external provenance and clock authenticity remain unverified.")
    return base


def audit_bound_frozen_batch(records, *, archives_by_match, cutoff_utc,
                             max_age_seconds=86400):
    """Require byte-bound source evidence for every frozen match before scoring.

    An entire batch fails closed on missing/mismatched archival evidence.
    Successful results remain UNVERIFIED research, not genuine pre-match OOS
    attestation: archived data and timestamps can be fabricated by a submitter.
    """
    if not isinstance(records, list) or not records or not isinstance(archives_by_match, dict):
        return {"status": "BLOCKED", "scored_matches": 0, "accuracy": None,
                "production_ready": False, "issues": ["invalid_records_or_archives"]}
    audits, issues, ids = [], [], set()
    for index, row in enumerate(records):
        if not isinstance(row, dict) or not _text(row.get("match_id")):
            issues.append({"index": index, "reason": "invalid_match_record"})
            continue
        mid = row["match_id"]
        if mid in ids:
            issues.append({"index": index, "reason": "duplicate_match_id"})
            continue
        ids.add(mid)
        evidence = archives_by_match.get(mid)
        if not isinstance(evidence, dict):
            issues.append({"index": index, "reason": "missing_archive"})
            continue
        a = audit_archived_evidence(
            evidence.get("captures"), raw_bodies=evidence.get("raw_bodies"),
            match_id=mid, kickoff_utc=row.get("kickoff_utc"),
            analysis_at_utc=row.get("frozen_at_utc"),
            max_age_seconds=max_age_seconds)
        if not a["eligible"]:
            issues.append({"index": index, "reason": "evidence_rejected", "details": a["issues"]})
        elif row.get("source_body_sha256") not in {
                entry["source_body_sha256"] for entry in a["validated_captures"]}:
            issues.append({"index": index, "reason": "frozen_record_source_unbound"})
        else:
            audits.append({"match_id": mid, "manifest_sha256": a["archive_manifest_sha256"]})
    if issues:
        return {"status": "BLOCKED", "scored_matches": 0, "accuracy": None,
                "production_ready": False, "issues": issues}
    score = audit_frozen_predictions(records, cutoff_utc=cutoff_utc)
    if score["status"] != "UNVERIFIED_RESEARCH_SCORE":
        return score
    score.update(status="BYTE_BOUND_UNVERIFIED_RESEARCH_SCORE",
                 evidence_manifest_sha256=_json_hash(sorted(audits, key=lambda x: x["match_id"])),
                 source_authenticated=False, timestamp_authenticated=False,
                 production_ready=False)
    return score
