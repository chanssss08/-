"""Append-only research freeze run registry for postmatch evidence collection.

This is NOT an independently timestamped prediction protocol. Each run ID is
used only to locate source+input+prediction artifacts and is not a signed
attestation; the official M100 release gate is deliberately not modified.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

MAX_ENTRIES = 500


def _utc(value):
    if not isinstance(value, str):
        raise ValueError("missing_utc_in_research_index")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid_research_index_timestamp") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("naive_research_index_timestamp")
    return dt.astimezone(timezone.utc)


def make_entry(report, *, raw_bytes=None):
    if (not isinstance(report, dict)
            or not re.fullmatch(r"\d{5,20}", str(report.get("github_run_id")))
            or report.get("status") != "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION"
            or report.get("production_ready") is not False
            or report.get("m100_release_gate_remains_closed") is not True
            or report.get("predeclared_untouched_cohort") is not False
            or report.get("auto_scored_matches") != 0
            or not isinstance(report.get("fixtures"), list)
            or not isinstance(report.get("frozen_research_forecasts"), int)
            or report["frozen_research_forecasts"] < 0):
        raise ValueError("not_an_eligible_forward_research_run")
    started = _utc(report.get("analysis_run_started_at_utc"))
    fixtures = [f for f in report["fixtures"]
                if isinstance(f, dict)
                and f.get("status") == "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"
                and f.get("real_forecast_frozen") is True]
    ids = [f.get("match_id") for f in fixtures]
    if (len(fixtures) != report["frozen_research_forecasts"]
            or len(set(ids)) != len(ids)
            or any(not isinstance(x, str) or not x for x in ids)
            or len(ids) > 100):
        raise ValueError("invalid_or_duplicate_forward_frozen_fixture_ids")
    digest = None
    if raw_bytes is not None:
        if not isinstance(raw_bytes, bytes):
            raise ValueError("raw_forward_index_must_be_bytes")
        digest = hashlib.sha256(raw_bytes).hexdigest()
    return {
        "run_id": str(report["github_run_id"]),
        "index_sha256": digest,
        "analysis_run_started_at_utc": started.isoformat(),
        "frozen_match_ids": ids,
        "frozen_match_count": len(ids),
        "source_history_verified": False,
        "production_ready": False,
    }


def append(existing, report, *, raw_bytes=None):
    if existing is None:
        existing = {"schema_version": 1, "status": "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY",
                    "runs": [], "production_ready": False}
    if (not isinstance(existing, dict) or existing.get("schema_version") != 1
            or existing.get("production_ready") is not False
            or existing.get("status") != "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY"
            or not isinstance(existing.get("runs"), list)):
        raise ValueError("invalid_existing_forward_run_registry")
    rows = existing["runs"]
    if len(rows) >= MAX_ENTRIES:
        raise ValueError("forward_run_registry_capacity_exceeded_archive_required")
    if any(not isinstance(row, dict) or not re.fullmatch(r"\d{5,20}", str(row.get("run_id")))
           or row.get("production_ready") is not False for row in rows):
        raise ValueError("invalid_existing_run_record")
    run_ids = [str(item["run_id"]) for item in rows]
    if len(run_ids) != len(set(run_ids)):
        raise ValueError("duplicate_existing_run_ids")
    item = make_entry(report, raw_bytes=raw_bytes)
    if item["run_id"] in run_ids:
        previous = rows[run_ids.index(item["run_id"])]
        if previous["frozen_match_ids"] != item["frozen_match_ids"]:
            raise ValueError("same_run_id_changed_frozen_cohort")
        if (previous.get("index_sha256") is not None
                and item["index_sha256"] is not None
                and previous["index_sha256"] != item["index_sha256"]):
            raise ValueError("same_run_id_changed_index_bytes")
        return existing
    return {**existing, "runs": rows + [item]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--previous-report", type=Path)
    args = parser.parse_args(argv)
    # On the first upgrade, preserve the existing forward run referenced by the
    # most recent main-branch index before recording the next run.
    old = (json.loads(args.registry.read_bytes()) if args.registry.exists() else None)
    if old is None and args.previous_report and args.previous_report.exists():
        raw_previous = args.previous_report.read_bytes()
        old = append(old, json.loads(raw_previous), raw_bytes=raw_previous)
    raw = args.report.read_bytes()
    updated = append(old, json.loads(raw), raw_bytes=raw)
    args.registry.parent.mkdir(parents=True, exist_ok=True)
    args.registry.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    print(json.dumps({"registry_entries": len(updated["runs"]),
                      "latest_run_id": updated["runs"][-1]["run_id"],
                      "production_ready": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
