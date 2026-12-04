"""Evidence-bound lifecycle of earliest frozen M100 prospective fixtures.

Distinguishes fixtures that have not kicked off from those possibly in play,
those eligible for 90-minute outcome recheck, and those still lacking original
ESPN evidence. No speculative score, future market quote, or newer model run
is substituted for the immutable earliest frozen forecast.

The registered freeze clocks and captured ESPN publisher are NOT independently
authenticated. This is research review scheduling, NOT production validation.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_unique_forward_cohort import _instant, _registry_runs
from scripts.m100_forward_review_selection import select

SHA = re.compile(r"[0-9a-f]{64}\Z")
GRACE = timedelta(hours=2)
RESEARCH_SCORED = "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY"
PENDING = {
    "AWAITING_POSSIBLE_FULL_TIME",
    "POSTMATCH_EVIDENCE_PENDING",
    "OUTCOME_OR_FROZEN_EVIDENCE_BLOCKED",
    "NOT_SCORED",
}


def _bound_index(raw, rid, info):
    """Read only declared index bytes; no execution of archived model code."""
    obj = json.loads(raw)
    if (hashlib.sha256(raw).hexdigest() != info["sha"]
            or not isinstance(obj, dict)
            or str(obj.get("github_run_id")) != rid
            or obj.get("status") != "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION"
            or obj.get("production_ready") is not False
            or obj.get("m100_release_gate_remains_closed") is not True
            or not isinstance(obj.get("fixtures"), list)
            or type(obj.get("frozen_research_forecasts")) is not int):
        raise ValueError("unbound_or_modified_frozen_research_index")
    rows = {}
    for item in obj["fixtures"]:
        if not isinstance(item, dict):
            raise ValueError("malformed_frozen_index_fixture")
        if item.get("status") != "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY":
            continue
        mid, kickoff = item.get("match_id"), _instant(item.get("espn_kickoff_utc"))
        if (not isinstance(mid, str) or mid in rows or kickoff is None
                or kickoff <= info["when"]
                or not SHA.fullmatch(str(item.get("manifest_sha256")))):
            raise ValueError("invalid_frozen_fixture_identity_or_time")
        rows[mid] = {"kickoff": kickoff, "manifest_sha": item["manifest_sha256"]}
    if (set(rows) != set(info["ids"])
            or len(rows) != obj["frozen_research_forecasts"]):
        raise ValueError("registered_original_fixtures_disagree")
    return rows


def _bound_review(review, rid, sha, fixture_ids, now):
    if (not isinstance(review, dict)
            or str(review.get("forward_run_id")) != rid
            or review.get("frozen_index_sha256") != sha
            or review.get("status") != "REAL_ESPN_POSTMATCH_RESEARCH_NOT_PRODUCTION"
            or review.get("production_ready") is not False
            or review.get("official_m100_release_gate_changed") is not False
            or review.get("official_m100_scored") != 0
            or review.get("publisher_identity_authenticated") is not False
            or review.get("source_timestamps_independently_attested") is not False
            or review.get("independent_untouched_holdout_verified") is not False):
        raise ValueError("unbound_or_production_promoted_postmatch_review")
    when = _instant(review.get("evaluated_at_utc"))
    cases = review.get("fixtures")
    if when is None or when > now or not isinstance(cases, list):
        raise ValueError("invalid_postmatch_review_time_or_cases")
    by_mid = {}
    for item in cases:
        if not isinstance(item, dict):
            raise ValueError("invalid_postmatch_case")
        mid = item.get("match_id")
        if not isinstance(mid, str) or mid in by_mid:
            raise ValueError("duplicate_or_missing_postmatch_fixture")
        by_mid[mid] = item
    if (set(by_mid) != set(fixture_ids)
            or review.get("total_frozen") != len(fixture_ids)
            or review.get("research_scored") != sum(
                x.get("status") == RESEARCH_SCORED for x in cases)
            or review.get("unresolved_frozen") != sum(
                x.get("status") != RESEARCH_SCORED for x in cases)):
        raise ValueError("postmatch_review_fixture_denominator_disagrees")
    return when, by_mid


def inspect(registry, selection, *, original_indexes, reviews, now_utc):
    runs = _registry_runs(registry)
    now = _instant(now_utc.isoformat() if isinstance(now_utc, datetime) else now_utc)
    if now is None or not isinstance(selection, dict):
        raise ValueError("invalid_lifecycle_evaluation_time")
    selected = selection.get("selected_primary_run_ids")
    if not isinstance(selected, list) or len(selected) != len(set(selected)):
        raise ValueError("invalid_primary_run_selection")
    # No user-supplied subset may cherry-pick an easier forecast cohort.
    expected = select(registry, now_utc=selection.get("evaluation_clock_utc"))
    if (selected != expected["selected_primary_run_ids"]
            or selection.get("registered_distinct_fixtures") != expected["registered_distinct_fixtures"]
            or selection.get("unselected_distinct_fixtures") != expected["unselected_distinct_fixtures"]
            or selection.get("status") != expected["status"]):
        raise ValueError("review_selection_disagrees_with_complete_registry")
    selected_set = set(selected)
    if not isinstance(original_indexes, dict) or not isinstance(reviews, dict):
        raise ValueError("missing_original_index_or_postmatch_maps")
    if set(original_indexes) - selected_set or set(reviews) - selected_set:
        raise ValueError("unexpected_unselected_run_evidence")

    owners = {}
    for rid, info in sorted(runs.items(), key=lambda a: (a[1]["when"], int(a[0]))):
        for mid in info["ids"]:
            owners.setdefault(mid, rid)

    items = []
    for rid in selected:
        info = runs[rid]
        owned = sorted(mid for mid in info["ids"] if owners[mid] == rid)
        raw = original_indexes.get(rid)
        if raw is None:
            for mid in owned:
                items.append({"match_id": mid, "earliest_frozen_run": rid,
                              "kickoff_utc": None,
                              "lifecycle": "ORIGINAL_FROZEN_INDEX_UNAVAILABLE",
                              "eligible_for_score": False})
            continue
        indexed = _bound_index(raw, rid, info)
        review = reviews.get(rid)
        review_when, cases = ((None, {}) if review is None
                              else _bound_review(review, rid, info["sha"],
                                                 info["ids"], now))
        for mid in owned:
            fixture = indexed[mid]
            kickoff = fixture["kickoff"]
            row = cases.get(mid)
            ready = now >= kickoff + GRACE
            if row is None:
                stage = "POSTMATCH_REVIEW_ARTIFACT_MISSING"
            else:
                status = row.get("status")
                if status == RESEARCH_SCORED:
                    if review_when < kickoff + GRACE:
                        raise ValueError("final_score_registered_before_fulltime_guard")
                    for key in ("raw_espn_body_sha256", "raw_capture_receipt_sha256"):
                        if not SHA.fullmatch(str(row.get(key))):
                            raise ValueError("scored_case_missing_original_scoreboard_hash")
                    if row.get("frozen_manifest_sha256") != fixture["manifest_sha"]:
                        raise ValueError("scored_case_frozen_manifest_disagrees")
                    if row.get("production_ready") is not False:
                        raise ValueError("scored_case_claimed_production")
                    stage = "INTERNALLY_SCORED_UNAUTHENTICATED"
                elif status == "AWAITING_POSSIBLE_FULL_TIME":
                    if review_when >= kickoff + GRACE:
                        raise ValueError("stale_wait_status_claimed_after_fulltime_guard")
                    stage = ("NOT_KICKED_OFF" if now < kickoff
                             else "MAY_BE_PLAYING" if not ready
                             else "DUE_TO_RECHECK_FINAL_SOURCE")
                elif status == "POSTMATCH_EVIDENCE_PENDING":
                    if review_when < kickoff + GRACE:
                        raise ValueError("outcome_pending_claimed_before_fulltime_guard")
                    stage = "90MIN_FINAL_SOURCE_NOT_CONFIRMED"
                elif status == "OUTCOME_OR_FROZEN_EVIDENCE_BLOCKED":
                    stage = "FROZEN_OR_RESULT_EVIDENCE_BLOCKED"
                elif status == "NOT_SCORED":
                    stage = "NOT_SCORED_OR_INCOMPLETE_EVIDENCE"
                else:
                    raise ValueError("unknown_postmatch_research_status")
            items.append({
                "match_id": mid,
                "earliest_frozen_run": rid,
                "kickoff_utc": kickoff.isoformat(),
                "fulltime_evidence_recheck_not_before_utc":
                    (kickoff + GRACE).isoformat(),
                "lifecycle": stage,
                "eligible_for_score": stage == "INTERNALLY_SCORED_UNAUTHENTICATED",
                "publisher_time_authenticated": False,
            })

    missing_primary = selection.get("unselected_primary_run_ids")
    if not isinstance(missing_primary, list):
        raise ValueError("missing_capacity_backlog")
    if len(items) + selection["unselected_distinct_fixtures"] != len(owners):
        raise ValueError("missing_or_duplicate_earliest_owned_fixture")
    counts = Counter(x["lifecycle"] for x in items)
    pending = sum(x["lifecycle"] != "INTERNALLY_SCORED_UNAUTHENTICATED" for x in items)
    earliest_due = min(
        (x["fulltime_evidence_recheck_not_before_utc"] for x in items
         if x["lifecycle"] in ("NOT_KICKED_OFF", "MAY_BE_PLAYING")
         and x["kickoff_utc"] is not None),
        default=None,
    )
    return {
        "status": "FORWARD_SCOREBOARD_LIFECYCLE_RESEARCH_UNAUTHENTICATED",
        "evaluated_at_utc": now.isoformat(),
        "registered_distinct_fixtures": len(owners),
        "selected_earliest_owner_runs": selected,
        "selected_distinct_fixtures": len(items),
        "capacity_unselected_distinct_fixtures": selection["unselected_distinct_fixtures"],
        "internally_scored_fixtures": counts["INTERNALLY_SCORED_UNAUTHENTICATED"],
        "unresolved_selected_fixtures": pending,
        "lifecycle_counts": dict(sorted(counts.items())),
        "next_possible_fulltime_recheck_utc": earliest_due,
        "fixtures": sorted(items, key=lambda x: (
            x["kickoff_utc"] if x["kickoff_utc"] else "9999", x["match_id"])),
        "frozen_source_original_bytes_rechecked": False,
        "scoreboard_source_original_bytes_rechecked": False,
        "bookmaker_or_espn_clock_authenticated": False,
        "historical_provenance_authenticated": False,
        "official_m100_accuracy_authorized": False,
        "production_ready": False,
        "interpretation": (
            "Earliest registered frozen forecasts only. Before kickoff and "
            "before kickoff+2h are normal pending states; after that, a final "
            "90-minute score still requires original ESPN outcome evidence. "
            "No later model forecast replaces a missing earliest freeze. "
            "Registry and recap timestamps are locally declared, not externally "
            "attested; no accuracy, ROI, opening odds or production approval."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--frozen-root", type=Path, required=True)
    parser.add_argument("--review-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("refusing_to_overwrite_prior_lifecycle_audit", file=sys.stderr)
        return 2
    try:
        registry = json.loads(args.registry.read_bytes())
        selection = json.loads(args.selection.read_bytes())
        originals, reports = {}, {}
        for rid in selection.get("selected_primary_run_ids", []):
            p = args.frozen_root / rid / "frozen_research_index.json"
            q = args.review_root / rid / "research_postmatch_review.json"
            if p.is_file():
                originals[rid] = p.read_bytes()
            if q.is_file():
                reports[rid] = json.loads(q.read_bytes())
        result = inspect(registry, selection, original_indexes=originals,
                         reviews=reports, now_utc=datetime.now(timezone.utc))
        result["registry_sha256"] = hashlib.sha256(args.registry.read_bytes()).hexdigest()
        result["review_selection_sha256"] = hashlib.sha256(args.selection.read_bytes()).hexdigest()
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        print(json.dumps({key: result[key] for key in (
            "status", "selected_distinct_fixtures",
            "internally_scored_fixtures", "unresolved_selected_fixtures",
            "lifecycle_counts", "next_possible_fulltime_recheck_utc",
            "production_ready")}, ensure_ascii=False))
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        print("POSTMATCH_LIFECYCLE_AUDIT_BLOCKED: " + str(exc)[:245], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
