"""Audit age of published M100 forward lifecycle evidence, without inventing scores.

A historical NOT_KICKED_OFF is an as-of status, not a permanent fact.
No model prediction, first-freeze or 90-minute result is altered.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from scripts.m100_unique_forward_cohort import _instant

STATUS = "FORWARD_SCOREBOARD_LIFECYCLE_RESEARCH_UNAUTHENTICATED"
WAITING = {"NOT_KICKED_OFF", "MAY_BE_PLAYING", "DUE_TO_RECHECK_FINAL_SOURCE"}
SCORED = "INTERNALLY_SCORED_UNAUTHENTICATED"
EVIDENCE_PENDING = {"POSTMATCH_REVIEW_ARTIFACT_MISSING", "90MIN_FINAL_SOURCE_NOT_CONFIRMED",
                    "FROZEN_OR_RESULT_EVIDENCE_BLOCKED", "NOT_SCORED_OR_INCOMPLETE_EVIDENCE"}
NO_KICKOFF_SOURCE = "ORIGINAL_FROZEN_INDEX_UNAVAILABLE"
GRACE = timedelta(hours=2)


def utc(value):
    if isinstance(value, datetime):
        value = value.isoformat()
    if not isinstance(value, str):
        raise ValueError("invalid_time_type")
    parsed = _instant(value)
    if parsed is None:
        raise ValueError("timezone_aware_iso_datetime_required")
    return parsed.astimezone(timezone.utc)


def assess_freshness(snapshot: dict, *, asof_utc, stale_after_hours=24.0):
    now = utc(asof_utc)
    if (type(stale_after_hours) not in (int, float)
            or not 0 < stale_after_hours <= 720
            or not isinstance(snapshot, dict)
            or snapshot.get("status") != STATUS
            or snapshot.get("production_ready") is not False
            or snapshot.get("official_m100_accuracy_authorized") is not False):
        raise ValueError("invalid_or_production_promoted_snapshot")
    evaluated = utc(snapshot.get("evaluated_at_utc"))
    if evaluated > now:
        raise ValueError("snapshot_evaluation_in_future")
    fixtures = snapshot.get("fixtures")
    if (not isinstance(fixtures, list)
            or type(snapshot.get("selected_distinct_fixtures")) is not int
            or len(fixtures) != snapshot["selected_distinct_fixtures"]):
        raise ValueError("missing_or_incorrect_fixture_denominator")
    ids, counts = set(), Counter()
    due, playing, upcoming, unresolved_other = [], [], [], []
    evidence_due, frozen_index_missing = [], []
    for row in fixtures:
        if not isinstance(row, dict):
            raise ValueError("malformed_fixture")
        mid, stage = row.get("match_id"), row.get("lifecycle")
        if not isinstance(mid, str) or not mid or mid in ids:
            raise ValueError("duplicate_or_missing_match_id")
        if not isinstance(stage, str) or not stage:
            raise ValueError("invalid_lifecycle_stage")
        ids.add(mid)
        counts[stage] += 1
        if stage == SCORED:
            if row.get("eligible_for_score") is not True:
                raise ValueError("scored_fixture_missing_eligibility")
            continue
        if row.get("eligible_for_score") is True:
            raise ValueError("unscored_fixture_has_score_eligibility")
        if stage == NO_KICKOFF_SOURCE:
            if (row.get("kickoff_utc") is not None
                    or row.get("fulltime_evidence_recheck_not_before_utc") is not None):
                raise ValueError("missing_frozen_index_must_not_invent_kickoff")
            frozen_index_missing.append(mid)
            unresolved_other.append({"match_id": mid, "stage": stage})
            continue
        if stage not in WAITING | EVIDENCE_PENDING:
            raise ValueError("unknown_unscored_lifecycle_stage")
        kickoff = utc(row.get("kickoff_utc"))
        ready = utc(row.get("fulltime_evidence_recheck_not_before_utc"))
        if ready != kickoff + GRACE:
            raise ValueError("recheck_time_must_equal_kickoff_plus_two_hours")
        if stage == "NOT_KICKED_OFF" and evaluated >= kickoff:
            raise ValueError("original_not_kicked_off_status_invalid_at_capture")
        if stage == "MAY_BE_PLAYING" and not kickoff <= evaluated < ready:
            raise ValueError("original_playing_status_invalid_at_capture")
        if stage == "DUE_TO_RECHECK_FINAL_SOURCE" and evaluated < ready:
            raise ValueError("original_due_status_claimed_early")
        if stage == "90MIN_FINAL_SOURCE_NOT_CONFIRMED" and evaluated < ready:
            raise ValueError("final_evidence_pending_claimed_before_recheck_time")
        record = {"match_id": mid, "frozen_run": row.get("earliest_frozen_run"),
                  "kickoff_utc": kickoff.isoformat(),
                  "recheck_not_before_utc": ready.isoformat(),
                  "original_lifecycle": stage}
        if now >= ready:
            due.append(record)
            if stage in EVIDENCE_PENDING:
                evidence_due.append(record)
        elif now >= kickoff:
            playing.append(record)
        else:
            upcoming.append(record)
    if dict(counts) != snapshot.get("lifecycle_counts"):
        raise ValueError("snapshot_lifecycle_counts_do_not_reconcile")
    if (snapshot.get("internally_scored_fixtures") != counts[SCORED]
            or snapshot.get("unresolved_selected_fixtures") != len(fixtures) - counts[SCORED]):
        raise ValueError("snapshot_scored_denominator_mismatch")
    hours = (now - evaluated).total_seconds() / 3600
    stale_due = [r for r in due if r["original_lifecycle"] in
                 ("NOT_KICKED_OFF", "MAY_BE_PLAYING")]
    if stale_due:
        state = "STALE_LIFECYCLE_SNAPSHOT_RECHECK_DUE"
    elif hours >= stale_after_hours:
        state = "STALE_LIFECYCLE_SNAPSHOT"
    elif due:
        state = "CURRENT_REPORT_WITH_DUE_EVIDENCE"
    else:
        state = "RESEARCH_SNAPSHOT_FRESH_NO_OVERDUE_RECHECK"
    return {
        "status": state, "snapshot_evaluated_at_utc": evaluated.isoformat(),
        "assessed_at_utc": now.isoformat(), "snapshot_age_hours": round(hours, 3),
        "is_snapshot_stale": hours >= stale_after_hours,
        "original_selected_distinct_fixtures": len(fixtures),
        "original_internally_scored_unverified": counts[SCORED],
        "original_unresolved": len(fixtures) - counts[SCORED],
        "due_for_original_90min_evidence_recheck": len(due),
        "due_due_to_missing_or_blocked_evidence": len(evidence_due),
        "frozen_indexes_missing_kickoff_count": len(frozen_index_missing),
        "frozen_indexes_to_restore": sorted(frozen_index_missing),
        "misleading_past_not_started_statuses": len(stale_due),
        "started_but_not_due": len(playing),
        "not_yet_kicked_off_at_assessment": len(upcoming),
        "other_pending_evidence_cases": len(unresolved_other),
        "due_fixture_ids": [r["match_id"] for r in due],
        "due_fixtures": sorted(due, key=lambda r: (r["recheck_not_before_utc"], r["match_id"])),
        "upcoming_fixtures": upcoming, "other_pending_fixtures": unresolved_other,
        "actual_scores_changed": False, "forecasts_rewritten": False,
        "original_source_receipts_reverified": False,
        "official_accuracy_authorized": False, "production_ready": False,
        "next_action": ("Recheck original 90-minute result receipts against the earliest "
                        "frozen forecast for due IDs; never retroactively infer scores."),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--asof-utc", default=datetime.now(timezone.utc).isoformat())
    parser.add_argument("--strict-overdue", action="store_true")
    args = parser.parse_args(argv)
    if args.output and args.output.exists():
        parser.error("refusing_to_overwrite_freshness_report")
    try:
        raw = args.snapshot.read_bytes()
        result = assess_freshness(json.loads(raw), asof_utc=args.asof_utc)
        result["snapshot_sha256"] = hashlib.sha256(raw).hexdigest()
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        parser.error(str(exc)[:230])
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2,
                                          allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "status", "original_selected_distinct_fixtures",
        "original_internally_scored_unverified", "original_unresolved",
        "due_for_original_90min_evidence_recheck",
        "not_yet_kicked_off_at_assessment", "production_ready")}, ensure_ascii=False))
    return 2 if args.strict_overdue and result["due_for_original_90min_evidence_recheck"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
