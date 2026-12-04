"""P1.8: reconcile stale research postmatch snapshots to FULL current freeze registry.

Metadata-only integrity and original-source acquisition queue: NOT a refreshed
result capture, verified outcome, prediction score or independent holdout.
No GitHub Actions, remote access, lineups, model changes, or synthetic fills.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sys

MATCH = re.compile(r"espn:[a-z]+\.[0-9]+:[0-9]+\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
SIDES = ("H", "D", "A")


def _instant(value):
    if not isinstance(value, str):
        raise ValueError("missing_iso_utc_instant")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid_iso_utc_instant") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("timezone_aware_utc_instant_required")
    return dt.astimezone(timezone.utc)


def _require(value, reason):
    if not value:
        raise ValueError(reason)


def _owning_freezes(registry):
    _require(isinstance(registry, dict) and
             registry.get("status") == "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY" and
             registry.get("production_ready") is False and
             isinstance(registry.get("runs"), list) and registry["runs"],
             "invalid_original_registry")
    runs, run_ids, original = [], set(), {}
    for run in registry["runs"]:
        _require(isinstance(run, dict), "invalid_registry_run")
        rid, mids, digest = run.get("run_id"), run.get("frozen_match_ids"), run.get("index_sha256")
        _require(type(rid) is str and rid.isdecimal() and rid not in run_ids and
                 type(digest) is str and SHA.fullmatch(digest) is not None and
                 isinstance(mids, list) and mids and
                 len(set(mids)) == len(mids) and
                 all(type(mid) is str and MATCH.fullmatch(mid) for mid in mids) and
                 type(run.get("frozen_match_count")) is int and
                 run["frozen_match_count"] == len(mids) and
                 run.get("production_ready") is False and
                 run.get("source_history_verified") is False,
                 "invalid_duplicate_or_promoted_registry_run")
        run_ids.add(rid)
        runs.append((_instant(run.get("analysis_run_started_at_utc")), int(rid), rid, mids, digest))
    for _, _, rid, mids, digest in sorted(runs):
        for mid in mids:
            original.setdefault(mid, {"match_id": mid, "earliest_frozen_run": rid,
                                      "earliest_frozen_index_sha256": digest})
    return original, run_ids


def audit(registry, lifecycle, calibration, scorecard, first, *, as_of_utc):
    """Reconcile earliest-freeze denominators without publishing partial accuracy."""
    now = _instant(as_of_utc)
    owners, run_ids = _owning_freezes(registry)
    _require(isinstance(lifecycle, dict) and
             lifecycle.get("status") == "FORWARD_SCOREBOARD_LIFECYCLE_RESEARCH_UNAUTHENTICATED" and
             lifecycle.get("production_ready") is False and
             lifecycle.get("official_m100_accuracy_authorized") is False and
             isinstance(lifecycle.get("fixtures"), list), "invalid_old_lifecycle_snapshot")
    original_snapshot = _instant(lifecycle.get("evaluated_at_utc"))
    _require(now >= original_snapshot, "audit_asof_before_original_lifecycle_snapshot")
    by_id = {}
    for item in lifecycle["fixtures"]:
        _require(isinstance(item, dict) and
                 type(item.get("match_id")) is str and item["match_id"] in owners and
                 item["match_id"] not in by_id and
                 item.get("earliest_frozen_run") == owners[item["match_id"]]["earliest_frozen_run"] and
                 item.get("publisher_time_authenticated") is False and
                 type(item.get("eligible_for_score")) is bool and
                 type(item.get("lifecycle")) is str,
                 "stale_lifecycle_identity_or_owner_conflict")
        cutoff = _instant(item.get("fulltime_evidence_recheck_not_before_utc"))
        kickoff = _instant(item.get("kickoff_utc"))
        _require(cutoff == kickoff + timedelta(hours=2), "unbound_fulltime_recheck_clock")
        by_id[item["match_id"]] = (item, cutoff)
    lcounts = Counter(row["lifecycle"] for row, _ in by_id.values())
    internal = lcounts.get("INTERNALLY_SCORED_UNAUTHENTICATED", 0)
    _require(type(lifecycle.get("registered_distinct_fixtures")) is int and
             lifecycle["registered_distinct_fixtures"] == len(by_id) and
             lifecycle.get("selected_distinct_fixtures") == len(by_id) and
             lifecycle.get("internally_scored_fixtures") == internal and
             lifecycle.get("unresolved_selected_fixtures") == len(by_id) - internal and
             lifecycle.get("lifecycle_counts") == dict(lcounts),
             "stale_lifecycle_published_counts_disagree")
    expected_runs = lifecycle.get("selected_earliest_owner_runs")
    _require(isinstance(expected_runs, list) and
             len(expected_runs) == len(set(expected_runs)) and
             all(r in run_ids for r in expected_runs) and
             all(owners[mid]["earliest_frozen_run"] in expected_runs for mid in by_id),
             "stale_lifecycle_selected_run_identity_mismatch")
    _require(isinstance(calibration, dict) and
             calibration.get("status") == "INCOMPLETE_COHORT_METRICS_WITHHELD" and
             calibration.get("registry_unique_fixtures") == len(by_id) and
             calibration.get("internally_scored_earliest_fixtures") == internal and
             calibration.get("unresolved_registry_unique_fixtures") == len(by_id)-internal and
             calibration.get("overall_research_metrics") is None and
             calibration.get("production_ready") is False and
             isinstance(scorecard, dict) and
             scorecard.get("status") == "INCOMPLETE_PROSPECTIVE_COHORT_NO_ACCURACY" and
             scorecard.get("all_registry_distinct_fixtures") == len(by_id) and
             scorecard.get("research_scored_distinct_fixtures") == internal and
             scorecard.get("unresolved_selected_distinct_fixtures") == len(by_id)-internal and
             scorecard.get("overall_accuracy_authorized") is False and
             scorecard.get("production_ready") is False,
             "historical_calibration_scorecard_snapshot_conflict")
    _require(isinstance(first, dict) and
             first.get("status") == "PERSISTED_FIRST_RESEARCH_SCORE_REFERENCES_UNAUTHENTICATED" and
             first.get("production_ready") is False and
             first.get("official_m100_accuracy_authorized") is False and
             isinstance(first.get("cases"), list),
             "invalid_first_confirmed_research_references")
    confirmed = set()
    for case in first["cases"]:
        _require(isinstance(case, dict), "invalid_first_reference_case")
        mid = case.get("match_id")
        _require(type(mid) is str and mid in by_id and mid not in confirmed and
                 case.get("earliest_frozen_run") == owners[mid]["earliest_frozen_run"] and
                 case.get("registered_index_sha256") == owners[mid]["earliest_frozen_index_sha256"] and
                 by_id[mid][0]["lifecycle"] == "INTERNALLY_SCORED_UNAUTHENTICATED" and
                 case.get("production_ready") is False and
                 case.get("source_time_authenticated") is False and
                 case.get("publisher_authenticated") is False,
                 "unbound_or_duplicate_first_research_score")
        goals, probs = case.get("actual_goals"), case.get("original_frozen_probabilities")
        _require(isinstance(goals, dict) and set(goals) == {"home", "away"} and
                 all(type(goals[k]) is int and 0 <= goals[k] <= 50 for k in ("home", "away")) and
                 isinstance(probs, dict) and set(probs) == set(SIDES) and
                 all(type(probs[k]) in (int, float) and math.isfinite(probs[k]) and
                     0 <= probs[k] <= 1 for k in SIDES) and
                 abs(math.fsum(probs.values()) - 1) < 0.000005,
                 "invalid_original_score_or_frozen_probability_mass")
        actual = "H" if goals["home"] > goals["away"] else "A" if goals["home"] < goals["away"] else "D"
        expected_hit = max(SIDES, key=lambda x: probs[x]) == actual
        expected_log = -math.log(max(probs[actual], 1e-15))
        expected_brier = math.fsum((probs[k] - (k == actual))**2 for k in SIDES)
        _require(case.get("actual_direction") == actual and
                 case.get("first_recomputed_top_choice_correct") is expected_hit and
                 type(case.get("first_recomputed_log_loss")) in (int, float) and
                 type(case.get("first_recomputed_brier")) in (int, float) and
                 math.isclose(case["first_recomputed_log_loss"], expected_log, rel_tol=0, abs_tol=1e-8) and
                 math.isclose(case["first_recomputed_brier"], expected_brier, rel_tol=0, abs_tol=1e-8),
                 "first_research_score_arithmetic_disagrees")
        confirmed.add(mid)
    _require(confirmed == {mid for mid, (row, _) in by_id.items()
                           if row["lifecycle"] == "INTERNALLY_SCORED_UNAUTHENTICATED"},
             "first_research_score_set_does_not_equal_lifecycle_scored_set")
    due, future, untracked = [], [], []
    for mid, owner in sorted(owners.items()):
        if mid not in by_id:
            untracked.append({**owner, "required_action": "RECOVER_ORIGINAL_FREEZE_AND_KICKOFF_EVIDENCE",
                              "kickoff_utc": None, "score_not_assumed": True})
        elif mid not in confirmed:
            row, deadline = by_id[mid]
            item = {"match_id": mid, "earliest_frozen_run": owner["earliest_frozen_run"],
                    "old_lifecycle": row["lifecycle"], "original_kickoff_utc": row["kickoff_utc"],
                    "fulltime_recheck_eligible_from_utc": row["fulltime_evidence_recheck_not_before_utc"],
                    "original_scoreboard_bytes_verified_in_this_audit": False}
            (due if now >= deadline else future).append(item)
    _require(len(due) + len(future) + len(untracked) + len(confirmed) == len(owners),
             "full_unique_registry_census_does_not_balance")
    return {
        "status": "CURRENT_REGISTRY_RECONCILED_SOURCE_RECOVERY_REQUIRED",
        "audit_as_of_utc": now.isoformat().replace("+00:00", "Z"),
        "previous_lifecycle_as_of_utc": original_snapshot.isoformat().replace("+00:00", "Z"),
        "registered_freeze_runs": len(run_ids),
        "current_unique_earliest_frozen_fixtures": len(owners),
        "published_lifecycle_unique_fixtures": len(by_id),
        "published_internally_scored_unauthenticated": len(confirmed),
        "due_for_new_original_scoreboard_capture": len(due),
        "not_yet_past_two_hour_guard": len(future),
        "untracked_in_old_lifecycle_need_original_freeze": len(untracked),
        "total_without_new_source_verified_score": len(due) + len(future) + len(untracked),
        "due_rechecks": sorted(due, key=lambda x: (x["fulltime_recheck_eligible_from_utc"], x["match_id"])),
        "future_rechecks": future,
        "untracked_original_freezes": untracked,
        "stale_lifecycle_snapshot": len(owners) != len(by_id),
        "aggregate_accuracy_withheld": True,
        "original_scoreboard_bytes_verified_in_this_audit": False,
        "source_publisher_and_timestamps_authenticated": False,
        "untouched_holdout_verified": False,
        "starting_lineups_used": False,
        "model_weights_modified": False,
        "selection_recommendation": "NO_CALL",
        "production_ready": False,
    }


def _unique_pairs(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate_json_key:" + k)
        result[k] = v
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--as-of-utc", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("REPORT_ALREADY_EXISTS", file=sys.stderr)
        return 2
    names = ("m100_forward_freeze_registry.json", "m100_forward_pending_lifecycle.json",
             "m100_forward_calibration_readiness.json", "m100_forward_scorecard_health.json",
             "m100_forward_first_confirmed_scores.json")
    try:
        documents, hashes = [], {}
        for name in names:
            raw = (args.data_root / name).read_bytes()
            hashes[name] = hashlib.sha256(raw).hexdigest()
            documents.append(json.loads(raw, object_pairs_hook=_unique_pairs))
        result = audit(*documents, as_of_utc=args.as_of_utc)
        result["input_file_sha256"] = hashes
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("P18_EVIDENCE_RECONCILIATION_BLOCKED:" + str(exc)[:300], file=sys.stderr)
        return 2
    print(json.dumps({k: result[k] for k in (
        "status", "current_unique_earliest_frozen_fixtures",
        "published_internally_scored_unauthenticated",
        "due_for_new_original_scoreboard_capture",
        "untracked_in_old_lifecycle_need_original_freeze",
        "aggregate_accuracy_withheld", "production_ready")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
