"""M100 P4.2 post-match learning gate.

Conversation recaps are useful for error analysis but cannot train or tune the
forecast model unless the original pre-kickoff forecast and post-match outcome
are independently source-bound. This gate never changes coefficients.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _clock(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def audit_record(record):
    if not isinstance(record, dict):
        return {"status": "RESEARCH_ONLY_NOT_LEARNABLE",
                "blockers": ["record_not_object"],
                "weight_update_authorized": False}
    blockers = []
    required_hashes = (
        "forecast_bundle_sha256", "outcome_source_sha256",
    )
    for key in required_hashes:
        if not isinstance(record.get(key), str) or not _SHA256.fullmatch(record[key]):
            blockers.append("missing_or_invalid_" + key)
    required_text = (
        "forecast_source_url", "outcome_source_url",
        "forecast_provider", "outcome_provider",
    )
    for key in required_text:
        if not isinstance(record.get(key), str) or not record[key].strip():
            blockers.append("missing_" + key)
    if record.get("predeclared_holdout") is not True:
        blockers.append("not_predeclared_untouched_holdout")
    if record.get("forecast_source_authenticated") is not True:
        blockers.append("forecast_source_not_independently_authenticated")
    if record.get("outcome_source_authenticated") is not True:
        blockers.append("outcome_source_not_independently_authenticated")
    frozen = _clock(record.get("forecast_frozen_at_utc"))
    kickoff = _clock(record.get("kickoff_utc"))
    observed = _clock(record.get("outcome_observed_at_utc"))
    if frozen is None:
        blockers.append("invalid_or_missing_forecast_freeze_clock")
    if kickoff is None:
        blockers.append("invalid_or_missing_kickoff_clock")
    if observed is None:
        blockers.append("invalid_or_missing_outcome_observation_clock")
    if frozen is not None and kickoff is not None and frozen >= kickoff:
        blockers.append("forecast_not_frozen_before_kickoff")
    if kickoff is not None and observed is not None and observed < kickoff:
        blockers.append("outcome_observed_before_kickoff")
    if blockers:
        status = "RESEARCH_ONLY_NOT_LEARNABLE"
    else:
        status = "ELIGIBLE_FOR_SEPARATE_OFFLINE_RESEARCH_REPLAY"
    return {
        "match_id": record.get("match_id"),
        "status": status,
        "blockers": blockers,
        "weight_update_authorized": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def audit_payload(payload):
    records = payload.get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise ValueError("records_must_be_a_list")
    audited = [audit_record(row) for row in records]
    return {
        "schema_version": 1,
        "status": "P42_POSTMATCH_LEARNING_ELIGIBILITY_AUDIT_ONLY",
        "records_seen": len(audited),
        "eligible_for_separate_offline_replay": sum(
            row["status"] == "ELIGIBLE_FOR_SEPARATE_OFFLINE_RESEARCH_REPLAY"
            for row in audited),
        "not_learnable": sum(
            row["status"] == "RESEARCH_ONLY_NOT_LEARNABLE" for row in audited),
        "records": audited,
        "coefficient_changes": 0,
        "weight_update_authorized": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    source, destination = Path(args.input), Path(args.output)
    if destination.exists():
        raise SystemExit("refusing_to_overwrite_existing_audit")
    payload = json.loads(source.read_text(encoding="utf-8"))
    report = audit_payload(payload)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
