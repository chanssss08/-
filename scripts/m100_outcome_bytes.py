"""Fail-closed byte binding for completed M100 research match outcomes.

This checks only whether declared outcome fields agree with retained raw JSON
bytes. It does NOT prove that the bytes came from the named publisher, that the
publisher was independent, or that retrieval/publication clocks are authentic.
"""
from __future__ import annotations

import hashlib
import json
import math

from market_validation.common import _instant

MAX_BYTES = 5_000_000
IDENTITY = ("match_id", "competition", "home_team", "away_team", "kickoff_utc")
RESULT_FIELDS = ("completed", "home_goals", "away_goals")


def _unique_object(pairs):
    item = {}
    for name, value in pairs:
        if name in item:
            raise ValueError("duplicate_source_json_key")
        item[name] = value
    return item


def _reject_constant(value):
    raise ValueError("invalid_nonfinite_json_constant")


def audit_outcome_bytes(outcome, raw, *, target):
    """Bind a result and fixture to exact stored JSON source bytes.

    An externally sourced feed with a different schema must first be archived
    in its original bytes with a transparent, independently audited adapter;
    never quietly accept a caller's assertion of equivalence.
    """
    if not isinstance(outcome, dict) or not isinstance(target, dict):
        raise ValueError("outcome_and_target_objects_required")
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("missing_or_oversized_raw_result")
    digest = hashlib.sha256(raw).hexdigest()
    if outcome.get("source_body_sha256") != digest:
        raise ValueError("raw_outcome_hash_mismatch")
    try:
        source = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                            parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError("invalid_raw_result_json") from exc
    if not isinstance(source, dict):
        raise ValueError("raw_result_not_object")
    for field in IDENTITY:
        if source.get(field) != outcome.get(field) or outcome.get(field) != target.get(field):
            raise ValueError("raw_result_fixture_identity_mismatch:" + field)
    for field in RESULT_FIELDS:
        if source.get(field) != outcome.get(field):
            raise ValueError("raw_result_value_mismatch:" + field)
    if source.get("completed") is not True:
        raise ValueError("uncompleted_source_match")
    for field in ("home_goals", "away_goals"):
        value = source.get(field)
        if type(value) is not int or not 0 <= value <= 50:
            raise ValueError("invalid_final_score:" + field)
    kickoff = _instant(outcome.get("kickoff_utc"))
    receipt = _instant(outcome.get("retrieved_at_utc"))
    if kickoff is None or receipt is None or receipt <= kickoff:
        raise ValueError("non_postmatch_result_acquisition")
    if "result" in source and source["result"] not in ("H", "D", "A"):
        raise ValueError("ambiguous_result_label")
    if "result" in source:
        h, a = source["home_goals"], source["away_goals"]
        inferred = "H" if h > a else "D" if h == a else "A"
        if source["result"] != inferred:
            raise ValueError("inconsistent_result_label")
    return {
        "status": "RAW_RESULT_BYTES_BOUND_UNAUTHENTICATED",
        "source_body_sha256": digest,
        "source_bytes": len(raw),
        "declared_source_url": outcome.get("source_url"),
        "source_identity_authenticated": False,
        "source_clock_authenticated": False,
        "production_ready": False,
    }
