"""Reconcile declared source claims; domains and labels are not authentication."""
from __future__ import annotations
import hashlib
import json
import re
from collections import defaultdict
from market_validation.common import _instant, _http_url, _text

FIXTURE_FIELDS = ("competition_id", "home_team_id", "away_team_id", "kickoff_utc")


def claim_sha256(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def reconcile_claims(claims, *, match_id, analysis_at_utc, max_age_seconds=86400):
    result = {"status": "BLOCKED", "fields": {}, "rejected_claims": [], "issues": [],
              "declared_fixture_consensus": False, "upstream_independence_verified": False,
              "external_provenance_authenticated": False, "production_ready": False}
    cutoff = _instant(analysis_at_utc)
    if not _text(match_id) or cutoff is None or type(max_age_seconds) is not int or max_age_seconds <= 0:
        result["issues"].append("invalid_reconciliation_window")
        return result
    if not isinstance(claims, list):
        result["issues"].append("claims_must_be_list")
        return result
    candidates, provider_groups = defaultdict(list), defaultdict(set)
    for i, row in enumerate(claims):
        try:
            if not isinstance(row, dict) or row.get("match_id") != match_id:
                raise ValueError("claim_fixture_mismatch")
            field = row.get("field")
            if not isinstance(field, str) or (field not in FIXTURE_FIELDS and not re.fullmatch(r"availability:[A-Za-z0-9._-]+:[A-Za-z0-9._-]+", field)):
                raise ValueError("unsupported_claim_field")
            if not all(_text(row.get(k)) for k in ("provider_id", "upstream_group", "source_pointer")) or not row["source_pointer"].startswith("/"):
                raise ValueError("source_identity_and_pointer_required")
            if not _http_url(row.get("source_url")) or not isinstance(row.get("source_body_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", row["source_body_sha256"]):
                raise ValueError("source_binding_required")
            observed, retrieved = _instant(row.get("observed_at_utc")), _instant(row.get("retrieved_at_utc"))
            if (observed is None or retrieved is None or observed > retrieved or retrieved > cutoff
                    or (cutoff - observed).total_seconds() > max_age_seconds):
                raise ValueError("invalid_late_or_stale_claim_time")
            value = row.get("value")
            if not _text(value) or row.get("value_sha256") != claim_sha256(value):
                raise ValueError("invalid_value_or_value_hash")
            if field == "kickoff_utc":
                kickoff = _instant(value)
                if kickoff is None or kickoff <= cutoff:
                    raise ValueError("invalid_or_started_fixture")
                value = kickoff.isoformat()
            elif field.startswith("availability:") and value not in {"OUT", "DOUBTFUL", "AVAILABLE", "SUSPENDED", "UNREGISTERED"}:
                raise ValueError("invalid_player_availability")
            provider, group = row["provider_id"].strip(), row["upstream_group"].strip()
            provider_groups[provider].add(group)
            candidates[(field, provider)].append((observed, value, group, i))
        except (ValueError, TypeError, OverflowError) as exc:
            result["rejected_claims"].append({"index": i, "reason": str(exc)})
    votes = defaultdict(list)
    for (field, provider), rows in candidates.items():
        if len(provider_groups[provider]) != 1:
            result["issues"].append("provider_claims_multiple_upstream_groups:" + provider)
            continue
        latest = max(x[0] for x in rows)
        chosen = [x for x in rows if x[0] == latest]
        if len({x[1] for x in chosen}) != 1:
            result["issues"].append("same_provider_snapshot_conflict:" + field + ":" + provider)
            continue
        votes[field].append({"provider_id": provider, "upstream_group": chosen[0][2],
                             "value": chosen[0][1], "claim_indexes": [x[3] for x in chosen]})
    for field in sorted(set(FIXTURE_FIELDS) | set(votes)):
        rows = votes[field]
        values = {x["value"] for x in rows}
        groups = {x["upstream_group"] for x in rows}
        status = "CONFLICT" if len(values) > 1 else "CONSISTENT_DECLARATIONS" if len(groups) >= 2 else "INSUFFICIENT_DECLARED_GROUPS"
        result["fields"][field] = {"status": status, "value": next(iter(values)) if len(values) == 1 else None,
                                   "declared_upstream_groups": sorted(groups), "support": rows}
    fixture_ok = all(result["fields"][f]["status"] == "CONSISTENT_DECLARATIONS" for f in FIXTURE_FIELDS)
    conflicts = any(x["status"] == "CONFLICT" for x in result["fields"].values())
    result["declared_fixture_consensus"] = fixture_ok and not result["issues"] and not result["rejected_claims"]
    if result["declared_fixture_consensus"] and not conflicts:
        result["status"] = "CONSISTENT_DECLARATIONS_NOT_AUTHENTICATED"
    elif conflicts:
        result["status"] = "SOURCE_CONFLICT"
    result["issues"] = sorted(set(result["issues"]))
    return result
