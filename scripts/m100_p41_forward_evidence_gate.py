"""M100 P4.1: auditable forward-cohort denominator + original-first-score gate.

Never infer a missing frozen forecast from a postmatch result. A technically
consistent, selected 15-match research subset is NOT a certified 50-match
prospective cohort. No model parameters or market data are changed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "registry": ("data/matches/m100_forward_freeze_registry.json",
                 "3eb2d99017d67c310ead6f54cfca578f01163046"),
    "frozen": ("data/matches/m100_durable_frozen_forecasts_index.json",
               "3cbe3fb6d263e0ea251f5e63d59e96c655358b40"),
    "first": ("data/matches/m100_forward_first_confirmed_scores.json",
              "4f4e6d352b0f83ec2838a18370ed91df191f6981"),
    "lifecycle": ("data/matches/m100_forward_pending_lifecycle.json",
                  "f91c5d637b8200bae962f6ee35a9fb5d62c35b7f"),
}
SHA = re.compile(r"[0-9a-f]{64}\Z")
SIDES = ("H", "D", "A")


def _need(ok, reason):
    if not ok:
        raise ValueError("p41_" + reason)


def _instant(value):
    _need(type(value) is str and bool(value), "invalid_utc_timestamp")
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("p41_invalid_utc_timestamp") from exc
    _need(d.tzinfo is not None and d.utcoffset() is not None,
          "timestamp_must_be_timezone_aware")
    return d.astimezone(timezone.utc)


def _hash(value):
    return type(value) is str and SHA.fullmatch(value) is not None


def _flags_false(value, *keys):
    _need(isinstance(value, dict) and all(value.get(k) is False for k in keys),
          "misleading_publisher_or_production_attestation")


def audit_forward_evidence(registry, frozen, first, lifecycle):
    _need(isinstance(registry, dict) and
          registry.get("status") == "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY",
          "invalid_registry_source")
    _need(isinstance(frozen, dict) and
          frozen.get("status") == "M100_ORIGINAL_FROZEN_FORECAST_BYTES_RETAINED_RESEARCH_ONLY",
          "invalid_frozen_index_source")
    _need(isinstance(first, dict) and
          first.get("status") == "PERSISTED_FIRST_RESEARCH_SCORE_REFERENCES_UNAUTHENTICATED",
          "invalid_first_score_source")
    _need(isinstance(lifecycle, dict) and
          lifecycle.get("status") == "FORWARD_SCOREBOARD_LIFECYCLE_RESEARCH_UNAUTHENTICATED",
          "invalid_lifecycle_source")
    _flags_false(registry, "production_ready")
    _flags_false(frozen, "production_ready", "publisher_identity_authenticated",
                 "external_timestamp_verified", "official_m100_accuracy_authorized",
                 "model_commit_identity_authenticated")
    _flags_false(first, "production_ready", "publisher_identity_authenticated",
                 "source_clocks_independently_attested",
                 "official_m100_accuracy_authorized")
    _flags_false(lifecycle, "production_ready", "official_m100_accuracy_authorized")
    runs = registry.get("runs")
    _need(isinstance(runs, list) and runs, "missing_registry_runs")
    records = []
    seen_runs = set()
    for run in runs:
        _need(isinstance(run, dict), "malformed_registry_run")
        rid, names, digest = (run.get("run_id"), run.get("frozen_match_ids"),
                              run.get("index_sha256"))
        _need(type(rid) is str and rid.isdecimal() and rid not in seen_runs and
              _hash(digest) and isinstance(names, list) and names and
              len(names) == len(set(names)) and
              all(type(mid) is str and mid.startswith("espn:") for mid in names) and
              type(run.get("frozen_match_count")) is int and
              run["frozen_match_count"] == len(names) and
              run.get("source_history_verified") is False and
              run.get("production_ready") is False,
              "registry_run_identity_or_counts_invalid")
        seen_runs.add(rid)
        records.append((_instant(run.get("analysis_run_started_at_utc")), rid, digest, names))
    owners = {}
    for clock, rid, digest, mids in sorted(records):
        for mid in mids:
            owners.setdefault(mid, (clock, rid, digest))
    cases = frozen.get("cases")
    _need(isinstance(cases, list) and cases, "missing_original_frozen_cases")
    frozen_by_id = {}
    for case in cases:
        _need(isinstance(case, dict), "malformed_original_frozen_case")
        mid = case.get("match_id")
        _need(type(mid) is str and mid in owners and mid not in frozen_by_id,
              "unregistered_or_duplicate_frozen_match")
        clock, rid, digest = owners[mid]
        _need(case.get("earliest_frozen_run") == rid and
              case.get("registered_index_sha256") == digest and
              _hash(case.get("original_frozen_manifest_sha256")) and
              _hash(case.get("original_frozen_prediction_sha256")) and
              case.get("publisher_identity_authenticated") is False and
              case.get("external_timestamp_verified") is False and
              case.get("production_ready") is False,
              "frozen_source_identity_or_claim_inconsistent")
        _need(clock < _instant(case.get("kickoff_utc")),
              "internal_freeze_clock_not_prior_to_kickoff")
        frozen_by_id[mid] = case
    original = first.get("cases")
    _need(isinstance(original, list), "missing_first_scorecases")
    _need(isinstance(lifecycle.get("fixtures"), list), "missing_lifecycle_fixtures")
    lifecycle_by_id = {}
    for item in lifecycle["fixtures"]:
        _need(isinstance(item, dict), "invalid_lifecycle_item")
        mid = item.get("match_id")
        _need(type(mid) is str and mid in frozen_by_id and mid not in lifecycle_by_id,
              "lifecycle_unknown_or_duplicate_match")
        _need(item.get("publisher_time_authenticated") is False, "lifecycle_claims_authenticated")
        lifecycle_by_id[mid] = item
    _need(set(lifecycle_by_id) == set(frozen_by_id),
          "selected_lifecycle_omits_or_adds_original_freeze")
    scored_lifecycle = {
        mid for mid, item in lifecycle_by_id.items()
        if item.get("lifecycle") == "INTERNALLY_SCORED_UNAUTHENTICATED"
    }
    original_by_id = {}
    sum_brier = sum_logloss = 0.0
    correct = 0
    for item in original:
        _need(isinstance(item, dict), "invalid_first_score")
        mid = item.get("match_id")
        _need(type(mid) is str and mid in frozen_by_id and mid not in original_by_id,
              "first_score_missing_frozen_owner_or_duplicate")
        ref = frozen_by_id[mid]
        _need(item.get("earliest_frozen_run") == ref.get("earliest_frozen_run")
              and item.get("registered_index_sha256") == ref.get("registered_index_sha256")
              and item.get("original_frozen_manifest_sha256") == ref.get("original_frozen_manifest_sha256")
              and item.get("source_time_authenticated") is False
              and item.get("publisher_authenticated") is False
              and item.get("production_ready") is False,
              "first_score_source_identity_or_auth_claim_invalid")
        prob = item.get("original_frozen_probabilities")
        _need(isinstance(prob, dict) and set(prob) == set(SIDES) and
              all(type(prob[k]) in (float, int) and math.isfinite(prob[k])
                  and 0 < prob[k] < 1 for k in SIDES),
              "invalid_original_three_way_probabilities")
        # Stored original forecasts are rounded to 6 decimal places;
        # preserve original values in scoring rather than renormalizing them.
        _need(abs(math.fsum(prob.values()) - 1) <= 1.5e-6,
              "rounded_original_probability_mass_invalid")
        goals = item.get("actual_goals")
        _need(isinstance(goals, dict) and
              all(type(goals.get(k)) is int and 0 <= goals[k] <= 50
                  for k in ("home", "away")), "invalid_actual_goals")
        h, a = goals["home"], goals["away"]
        side = "H" if h > a else "A" if a > h else "D"
        _need(item.get("actual_direction") == side, "score_direction_mismatch")
        brier = math.fsum((prob[k] - (k == side)) ** 2 for k in SIDES)
        logloss = -math.log(prob[side])
        top = max(SIDES, key=lambda k: prob[k]) == side
        _need(type(item.get("first_recomputed_brier")) in (int, float) and
              type(item.get("first_recomputed_log_loss")) in (int, float) and
              math.isfinite(item["first_recomputed_brier"]) and
              math.isfinite(item["first_recomputed_log_loss"]) and
              abs(brier - item["first_recomputed_brier"]) < 1e-10 and
              abs(logloss - item["first_recomputed_log_loss"]) < 1e-10 and
              item.get("first_recomputed_top_choice_correct") is top,
              "first_score_proper_metric_drift")
        original_by_id[mid] = item
        sum_brier += brier
        sum_logloss += logloss
        correct += top
    _need(set(original_by_id) == scored_lifecycle,
          "selected_lifecycle_and_first_score_not_equal")
    _need(lifecycle.get("internally_scored_fixtures") == len(original_by_id)
          and type(lifecycle.get("internally_scored_fixtures")) is int,
          "lifecycle_scored_count_mismatch")
    _need(lifecycle.get("selected_distinct_fixtures") == len(lifecycle_by_id)
          and type(lifecycle.get("selected_distinct_fixtures")) is int,
          "lifecycle_selected_denominator_mismatch")
    registered, durable, scored = len(owners), len(frozen_by_id), len(original_by_id)
    # Recovered prediction bytes cannot be used to fill missing original freezes.
    _need(scored <= durable <= registered, "frozen_evidence_denominator_corrupt")
    return {
        "status": "P41_FULL_REGISTERED_COHORT_STILL_INCOMPLETE_RESEARCH_ONLY"
                  if scored != registered else
                  "P41_COMPLETE_INTERNAL_COHORT_BUT_UNAUTHENTICATED",
        "registered_unique_fixtures": registered,
        "original_frozen_forecast_records": durable,
        "first_scored_subset_records": scored,
        "registered_without_original_freeze": sorted(set(owners) - set(frozen_by_id)),
        "frozen_without_first_score": sorted(set(frozen_by_id) - set(original_by_id)),
        "internal_research_subset_not_official": {
            "n": scored, "top_choice_hits": correct,
            "top_choice_fraction": round(correct / scored, 8) if scored else None,
            "one_x_two_brier": round(sum_brier / scored, 8) if scored else None,
            "one_x_two_logloss": round(sum_logloss / scored, 8) if scored else None,
            "not_a_random_or_untouched_holdout": True,
        },
        "missing_original_prediction_backfill_allowed": False,
        "publisher_or_kickoff_timestamp_independently_verified": False,
        "complete_cohort_scored": scored == registered,
        "official_1x2_accuracy_authorized": False,
        "official_over_under_and_asian_brier_authorized": False,
        "model_weights_changed": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def git_blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args(argv)
    if args.output.exists():
        print("P41_REFUSE_TO_OVERWRITE_RESEARCH_RECEIPT")
        return 2
    try:
        inputs = {}
        for name, (path, sha) in FILES.items():
            raw = (args.root / path).read_bytes()
            if git_blob_sha(raw) != sha:
                raise ValueError("p41_" + name + "_source_blob_changed")
            inputs[name] = json.loads(raw.decode("utf-8"))
        report = audit_forward_evidence(
            inputs["registry"], inputs["frozen"], inputs["first"], inputs["lifecycle"])
        report["source_git_blob_sha"] = {k: v[1] for k, v in FILES.items()}
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, OverflowError) as exc:
        report = {"status": "P41_FORWARD_COHORT_AUDIT_BLOCKED",
                  "reason": str(exc)[:250], "production_ready": False,
                  "selection_recommendation": "NO_CALL"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2, allow_nan=False)
        out.write("\n")
    return 0 if report["status"].startswith("P41_FULL_") or report["status"].startswith("P41_COMPLETE_") else 1


if __name__ == "__main__":
    raise SystemExit(main())
