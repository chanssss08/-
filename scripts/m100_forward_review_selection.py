"""Select earliest immutable M100 forecast runs for prospective postmatch review.

The rolling "last seven days" run filter loses the ONLY eligible primary
freeze when a still-unresolved fixture ages out. Later forecasts must never
replace its missing score. Select primary *registered* runs, including older
runs, rather than redundant later runs; report capacity and artifact age
separately. No publisher clocks or original ESPN sources are authenticated.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.m100_unique_forward_cohort import _instant, _registry_runs

MAX_RUNS = 25
ARTIFACT_RETENTION_DAYS = 90


def select(registry, *, now_utc, max_runs=MAX_RUNS):
    runs = _registry_runs(registry)
    when = _instant(now_utc.isoformat() if isinstance(now_utc, datetime) else now_utc)
    if (type(max_runs) is not int or not 1 <= max_runs <= MAX_RUNS
            or when is None):
        raise ValueError("invalid_review_selection_clock_or_capacity")
    ordered = sorted(runs.items(), key=lambda r: (r[1]["when"], int(r[0])))
    owner = {}
    for rid, item in ordered:
        if item["when"] > when:
            raise ValueError("freeze_run_declared_in_the_future")
        for mid in item["ids"]:
            owner.setdefault(mid, rid)
    by_run = Counter(owner.values())
    primary = [(rid, row) for rid, row in ordered if rid in by_run]
    selected = primary[:max_runs]
    backlog = primary[max_runs:]
    cutoff = when - timedelta(days=ARTIFACT_RETENTION_DAYS)
    past_retention = [rid for rid, row in selected if row["when"] < cutoff]
    return {
        "status": ("PRIMARY_FREEZE_REVIEW_CAPACITY_EXCEEDED" if backlog
                   else "PRIMARY_FREEZE_REVIEW_SELECTED_UNAUTHENTICATED"),
        "registry_runs": len(runs),
        "registered_distinct_fixtures": len(owner),
        "registered_primary_runs": len(primary),
        "duplicate_only_later_runs_not_fetched": len(runs) - len(primary),
        "review_max_primary_runs": max_runs,
        "selected_primary_run_ids": [rid for rid, _ in selected],
        "selected_distinct_fixtures": sum(by_run[rid] for rid, _ in selected),
        "unselected_primary_run_ids": [rid for rid, _ in backlog],
        "unselected_distinct_fixtures": sum(by_run[rid] for rid, _ in backlog),
        "selected_primary_runs_older_than_artifact_retention": past_retention,
        "retention_days_for_original_workflow_artifacts": ARTIFACT_RETENTION_DAYS,
        "evaluation_clock_utc": when.isoformat(),
        "earliest_registered_freezes_only": True,
        "backfill_from_later_freezes_allowed": False,
        "original_sources_authenticated": False,
        "research_accuracy_authorized": False,
        "production_ready": False,
        "interpretation": (
            "Select earliest frozen prediction owner for each ESPN fixture, "
            "even if older than seven days. Expired/missing GitHub artifacts "
            "stay unresolved; a later run NEVER substitutes. More than 25 "
            "primary runs form an explicit unreviewed capacity backlog."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--run-ids-output", type=Path, required=True)
    parser.add_argument("--audit-output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.run_ids_output.exists() or args.audit_output.exists():
        print("refusing_to_overwrite_prior_review_selection", file=sys.stderr)
        return 2
    try:
        raw = args.registry.read_bytes()
        report = select(json.loads(raw), now_utc=datetime.now(timezone.utc))
        report["registry_sha256"] = hashlib.sha256(raw).hexdigest()
        args.run_ids_output.parent.mkdir(parents=True, exist_ok=True)
        args.audit_output.parent.mkdir(parents=True, exist_ok=True)
        args.run_ids_output.write_text(
            "".join(rid + "\n" for rid in report["selected_primary_run_ids"]),
            encoding="utf-8",
        )
        args.audit_output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        print(json.dumps({k: report[k] for k in (
            "status", "registered_distinct_fixtures", "selected_primary_run_ids",
            "unselected_distinct_fixtures", "selected_primary_runs_older_than_artifact_retention",
            "production_ready")}, ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        print("EARLIEST_REVIEW_SELECTION_BLOCKED: " + str(exc)[:230], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
