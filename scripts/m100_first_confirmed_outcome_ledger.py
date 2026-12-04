"""Append-only M100 prospective outcome references beyond 90-day Actions retention.

Keeps the FIRST internally consistent, earliest-frozen 90-minute result and
its original SHA references when later ESPN re-fetches fail. It does NOT
preserve or reauthenticate ESPN original response bytes or the frozen original
model input. A previously scored case which is not source-confirmed again
remains a *historical reference*, NOT a newly verified score or a reason to
release model accuracy.

Conflicting subsequent score/probability/source-identity claims FAIL CLOSED;
neither a newer forecast nor a new provider result may silently overwrite an
existing first research-evidence record. This is research-only retention.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_unique_forward_cohort import (
    _registry_runs, _score, evaluate_unique_forward_cohort, SCORED_STATUS,
)

STATUS = "PERSISTED_FIRST_RESEARCH_SCORE_REFERENCES_UNAUTHENTICATED"
SCHEMA = 1
SHA = re.compile(r"[a-f0-9]{64}\Z")
RUN = re.compile(r"[0-9]{5,20}\Z")
MID = re.compile(r"espn:[a-z]+\.[0-9]+:[0-9]+\Z")
MAX_CASES = 5000


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def blank():
    return {
        "schema_version": SCHEMA, "status": STATUS,
        "production_ready": False,
        "publisher_identity_authenticated": False,
        "source_clocks_independently_attested": False,
        "full_original_espn_response_bytes_persisted": False,
        "full_original_frozen_prediction_bytes_persisted": False,
        "official_m100_accuracy_authorized": False,
        "cases": [],
    }


def _identity(case):
    return {
        key: case[key] for key in
        ("match_id", "earliest_frozen_run", "registered_index_sha256",
         "original_frozen_manifest_sha256", "actual_goals",
         "actual_direction", "original_frozen_probabilities")
    }


def _case_data(sample, mid, rid, index_sha, review_bytes_sha, workflow_id):
    score = _score(sample, mid)
    raw = sample["score"]
    core = {
        "match_id": mid,
        "earliest_frozen_run": rid,
        "registered_index_sha256": index_sha,
        "original_frozen_manifest_sha256": sample["frozen_manifest_sha256"],
        "actual_goals": dict(raw["actual_goals"]),
        "actual_direction": score["actual"],
        "original_frozen_probabilities": dict(raw["frozen_probabilities"]),
    }
    saved = {
        **core,
        "first_postmatch_workflow_run": workflow_id,
        "first_bound_research_postmatch_review_sha256": review_bytes_sha,
        "first_captured_original_espn_response_sha256":
            sample["raw_espn_body_sha256"],
        "first_captured_receipt_sha256": sample["raw_capture_receipt_sha256"],
        "first_recomputed_top_choice_correct": score["correct"],
        "first_recomputed_brier": score["brier"],
        "first_recomputed_log_loss": score["log_loss"],
        "first_source_fixture_and_outcome_fingerprint_sha256": sha(core),
        "original_scoreboard_bytes_available_in_this_repo": False,
        "source_time_authenticated": False,
        "publisher_authenticated": False,
        "production_ready": False,
    }
    saved["record_sha256"] = sha(saved)
    return saved


def _validate_record(item, owners, runs):
    if (not isinstance(item, dict) or
            not isinstance(item.get("match_id"), str) or
            MID.fullmatch(item["match_id"]) is None or
            item["match_id"] not in owners or
            item.get("earliest_frozen_run") != owners[item["match_id"]]):
        raise ValueError("archived_research_case_does_not_match_earliest_owner")
    rid = item["earliest_frozen_run"]
    if item.get("registered_index_sha256") != runs[rid]["sha"]:
        raise ValueError("stored_original_freeze_index_sha_mismatch")
    for key in (
            "original_frozen_manifest_sha256",
            "first_bound_research_postmatch_review_sha256",
            "first_captured_original_espn_response_sha256",
            "first_captured_receipt_sha256",
            "first_source_fixture_and_outcome_fingerprint_sha256",
            "record_sha256"):
        if not isinstance(item.get(key), str) or SHA.fullmatch(item[key]) is None:
            raise ValueError("missing_original_capture_sha_reference:" + key)
    if (not isinstance(item.get("first_postmatch_workflow_run"), str) or
            RUN.fullmatch(item["first_postmatch_workflow_run"]) is None or
            item.get("source_time_authenticated") is not False or
            item.get("publisher_authenticated") is not False or
            item.get("original_scoreboard_bytes_available_in_this_repo") is not False or
            item.get("production_ready") is not False):
        raise ValueError("archived_score_publisher_or_production_promotion")
    fixture = item.get("actual_goals")
    probs = item.get("original_frozen_probabilities")
    if (not isinstance(fixture, dict) or set(fixture) != {"home", "away"}
            or any(type(fixture[k]) is not int or not 0 <= fixture[k] <= 50
                   for k in ("home", "away"))
            or not isinstance(probs, dict) or set(probs) != {"H", "D", "A"}):
        raise ValueError("invalid_stored_scored_fixture")
    from scripts.m100_unique_forward_cohort import _valid_frozen_probability_mass
    if not _valid_frozen_probability_mass(probs):
        raise ValueError("invalid_archived_frozen_probability_mass")
    expected = ("H" if fixture["home"] > fixture["away"] else
                "A" if fixture["home"] < fixture["away"] else "D")
    if expected != item.get("actual_direction"):
        raise ValueError("archived_direction_disagrees_with_90min_goals")
    candidate = {
        "match_id": item["match_id"],
        "status": SCORED_STATUS,
        "official_release_gate_scored": False, "production_ready": False,
        "original_json_m100_release_gate_binding": False,
        "source_identity_authenticated": False, "source_clock_authenticated": False,
        "raw_espn_body_sha256": item["first_captured_original_espn_response_sha256"],
        "raw_capture_receipt_sha256": item["first_captured_receipt_sha256"],
        "frozen_manifest_sha256": item["original_frozen_manifest_sha256"],
        "score": {
            "actual_goals": fixture, "actual_direction": expected,
            "frozen_probabilities": probs,
            "top_choice_correct": item.get("first_recomputed_top_choice_correct"),
            "multiclass_brier": item.get("first_recomputed_brier"),
            "log_loss": item.get("first_recomputed_log_loss"),
        },
    }
    _score(candidate, item["match_id"])
    if (sha(_identity(item)) != item["first_source_fixture_and_outcome_fingerprint_sha256"] or
            sha({k:v for k,v in item.items() if k != "record_sha256"}) != item["record_sha256"]):
        raise ValueError("modified_first_confirmed_case_hash")
    return True


def _registry_owners(registry):
    runs = _registry_runs(registry)
    ownership = {}
    for rid, run in sorted(runs.items(), key=lambda x: (x[1]["when"], int(x[0]))):
        for mid in run["ids"]:
            ownership.setdefault(mid, rid)
    return runs, ownership


def validate(registry, ledger):
    runs, owners = _registry_owners(registry)
    if (not isinstance(ledger, dict) or
            ledger.get("schema_version") != SCHEMA or
            ledger.get("status") != STATUS or
            any(ledger.get(flag) is not False for flag in (
                "production_ready", "publisher_identity_authenticated",
                "source_clocks_independently_attested",
                "full_original_espn_response_bytes_persisted",
                "full_original_frozen_prediction_bytes_persisted",
                "official_m100_accuracy_authorized")) or
            not isinstance(ledger.get("cases"), list) or
            len(ledger["cases"]) > MAX_CASES):
        raise ValueError("invalid_research_score_retention_contract")
    seen = set()
    for item in ledger["cases"]:
        _validate_record(item, owners, runs)
        if item["match_id"] in seen:
            raise ValueError("duplicate_persisted_fixture_result")
        seen.add(item["match_id"])
    if [x["match_id"] for x in ledger["cases"]] != sorted(seen):
        raise ValueError("persistent_evidence_records_not_stably_sorted")
    return {
        "status": "VALID_EARLIEST_RESEARCH_CASE_REFERENCES_NOT_RAW_SOURCE",
        "registered_distinct_fixtures": len(owners),
        "persistent_first_confirmed_score_references": len(seen),
        "full_original_provider_bytes_available": False,
        "source_publisher_authenticated": False,
        "official_research_accuracy_authorized": False,
        "production_ready": False,
    }


def merge(registry, existing, reviews, *, current_postmatch_run_id):
    if (not isinstance(current_postmatch_run_id, str) or
            RUN.fullmatch(current_postmatch_run_id) is None or
            not isinstance(reviews, dict)):
        raise ValueError("invalid_postmatch_evidence_archive_run")
    runs, owners = _registry_owners(registry)
    validate(registry, existing)
    records = {x["match_id"]: x for x in existing["cases"]}
    current_ids = set()
    newly = 0
    reaffirmed = 0
    for rid, source in sorted(reviews.items()):
        if rid not in runs or not isinstance(source, tuple) or len(source) != 2:
            raise ValueError("unregistered_original_run_review")
        doc, review_raw = source
        if (not isinstance(review_raw, bytes) or
                not isinstance(doc, dict) or
                doc.get("forward_run_id") != rid or
                doc.get("frozen_index_sha256") != runs[rid]["sha"] or
                doc.get("status") != "REAL_ESPN_POSTMATCH_RESEARCH_NOT_PRODUCTION" or
                doc.get("production_ready") is not False or
                doc.get("official_m100_scored") != 0 or
                doc.get("official_m100_release_gate_changed") is not False or
                doc.get("publisher_identity_authenticated") is not False or
                doc.get("source_timestamps_independently_attested") is not False or
                doc.get("independent_untouched_holdout_verified") is not False or
                not isinstance(doc.get("fixtures"), list) or
                len(doc["fixtures"]) != len(runs[rid]["ids"]) or
                {s.get("match_id") for s in doc["fixtures"]} != set(runs[rid]["ids"])):
            raise ValueError("unbound_or_relabelled_score_source_run")
        if json.loads(review_raw) != doc:
            raise ValueError("review_bytes_and_parsed_case_disagree")
        for sample in doc["fixtures"]:
            mid = sample["match_id"]
            if owners[mid] != rid or sample.get("status") != SCORED_STATUS:
                continue
            current_ids.add(mid)
            item = _case_data(sample, mid, rid, runs[rid]["sha"],
                              hashlib.sha256(review_raw).hexdigest(),
                              current_postmatch_run_id)
            if mid in records:
                if _identity(item) != _identity(records[mid]):
                    raise ValueError("conflicting_frozen_result_or_prediction_for_original_fixture:" + mid)
                reaffirmed += 1
            else:
                records[mid] = item
                newly += 1
    result = {**existing, "cases": [records[mid] for mid in sorted(records)]}
    validate(registry, result)
    previous_not_confirmed = len(set(records) - current_ids)
    return result, {
        "status": "APPEND_ONLY_RESEARCH_SOURCE_REFERENCES_NOT_REVALIDATED_ORIGINAL_BYTES",
        "registered_distinct_fixtures": len(owners),
        "previous_and_new_first_research_scores": len(records),
        "new_first_research_score_references": newly,
        "current_reconfirmed_earliest_fixtures": reaffirmed,
        "previously_recorded_not_reconfirmed_in_current_review": previous_not_confirmed,
        "first_score_capture_file_hashes_anchored": True,
        "original_provider_json_bytes_persisted": False,
        "historical_source_clock_independently_authenticated": False,
        "whole_cohort_accuracy_authorized": False,
        "production_ready": False,
        "interpretation": (
            "Persistent first-reported research score references survive later "
            "ESPN fetch failures, without using those old claims to count a "
            "new, independently confirmed score. Contradictions hard-fail "
            "rather than overwriting the earliest fixture result. Full raw "
            "original responses stay in 90-day Actions artifacts, not this file."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--existing", type=Path, required=True)
    parser.add_argument("--review-root", type=Path, required=True)
    parser.add_argument("--current-workflow-run", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--audit-output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists() or args.audit_output.exists():
        print("refusing_to_overwrite_published_evidence_archive", file=sys.stderr)
        return 2
    try:
        registry = json.loads(args.registry.read_bytes())
        existing = (json.loads(args.existing.read_bytes())
                    if args.existing.is_file() else blank())
        from scripts.m100_forward_review_selection import select
        selector = select(registry, now_utc=datetime.now(timezone.utc))
        reviews = {}
        for rid in selector["selected_primary_run_ids"]:
            p = args.review_root / rid / "research_postmatch_review.json"
            if p.exists():
                raw = p.read_bytes()
                reviews[rid] = (json.loads(raw), raw)
        result, audit = merge(registry, existing, reviews,
                              current_postmatch_run_id=args.current_workflow_run)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
            encoding="utf-8")
        args.audit_output.write_text(
            json.dumps(audit, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
            encoding="utf-8")
        print(json.dumps(audit, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        print("PERSISTENT_RESEARCH_EVIDENCE_ARCHIVE_BLOCKED: "+str(exc)[:260],
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
