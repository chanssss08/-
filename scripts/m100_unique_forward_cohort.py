"""Deduplicate real forward research predictions by fixture before evaluation.

When repeated automation freezes the same event, only the earliest REGISTERED
freeze may contribute to distinct-match research diagnostics. Later freezes
cannot replace a missing early freeze or boost sample size. Registry clocks
and underlying source identity are NOT independently authenticated.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import math
import re

STATUS = "UNAUTHENTICATED_DISTINCT_FIXTURE_RESEARCH_DIAGNOSTIC"
RUN_FORMAT = re.compile(r"[0-9]{5,20}\Z")
SHA_FORMAT = re.compile(r"[a-f0-9]{64}\Z")
SCORED_STATUS = "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY"
SIDES = ("H", "D", "A")


def _instant(value):
    if not isinstance(value, str):
        raise ValueError("missing_declared_freeze_time")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("malformed_declared_freeze_time") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("unaware_declared_freeze_time")
    return parsed.astimezone(timezone.utc)


def _run_id(value):
    if not isinstance(value, str) or RUN_FORMAT.fullmatch(value) is None:
        raise ValueError("invalid_forward_run_id")
    return value


def _registry_runs(registry):
    if (not isinstance(registry, dict) or registry.get("schema_version") != 1
            or registry.get("status") != "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY"
            or registry.get("production_ready") is not False
            or not isinstance(registry.get("runs"), list)
            or len(registry["runs"]) > 500):
        raise ValueError("invalid_forward_registry")
    runs = {}
    for entry in registry["runs"]:
        if not isinstance(entry, dict):
            raise ValueError("malformed_registry_entry")
        rid = _run_id(entry.get("run_id"))
        if rid in runs or entry.get("production_ready") is not False:
            raise ValueError("duplicate_or_production_ready_registry_run")
        when = _instant(entry.get("analysis_run_started_at_utc"))
        ids, sha = entry.get("frozen_match_ids"), entry.get("index_sha256")
        if (not isinstance(ids, list) or len(ids) > 100
                or any(not isinstance(mid, str) or not re.fullmatch(
                    r"espn:[a-z]+\.[0-9]+:[0-9]+", mid) for mid in ids)
                or len(ids) != len(set(ids))
                or type(entry.get("frozen_match_count")) is not int
                or entry["frozen_match_count"] != len(ids)
                or not isinstance(sha, str) or SHA_FORMAT.fullmatch(sha) is None):
            raise ValueError("invalid_frozen_run_index_identity")
        runs[rid] = {"when": when, "ids": ids, "sha": sha}
    return runs


def _valid_frozen_probability_mass(probs):
    """Validate the original archived 1X2 triplet without rewriting any price.

    Historical M100 stores each class to six decimal places. Three correctly
    rounded values may sum to 0.999999 or 1.000001 even if their unrounded
    mass was 1. Using binary floats to compare `abs(sum - 1) > 1e-6`
    incorrectly rejects the 0.999999 example. Decimal(str(...)) exactly
    recovers the decimal values serialized in the frozen JSON.
    The allowed discrepancy for a six-place triplet is at most 1.5e-6
    (three independent 0.5e-6 rounding errors). Non-six-place data continue
    to use the stricter original 1e-6 bound.
    """
    if not isinstance(probs, dict) or set(probs) != set(SIDES):
        return False
    if any(type(probs[k]) not in (int, float) or not math.isfinite(probs[k])
           or not 0 <= probs[k] <= 1 for k in SIDES):
        return False
    values = [Decimal(str(probs[k])) for k in SIDES]
    rounded_six = all(value == value.quantize(Decimal("0.000001"))
                      for value in values)
    tolerance = Decimal("0.0000015" if rounded_six else "0.000001")
    return abs(sum(values) - Decimal(1)) <= tolerance


def _score(sample, mid):
    if (not isinstance(sample, dict) or sample.get("match_id") != mid
            or sample.get("status") != SCORED_STATUS
            or sample.get("official_release_gate_scored") is not False
            or sample.get("production_ready") is not False
            or sample.get("original_json_m100_release_gate_binding") is not False
            or sample.get("source_identity_authenticated") is not False
            or sample.get("source_clock_authenticated") is not False):
        raise ValueError("invalid_unverified_postmatch_score_status")
    for field in ("raw_espn_body_sha256", "raw_capture_receipt_sha256",
                  "frozen_manifest_sha256"):
        if not isinstance(sample.get(field), str) or SHA_FORMAT.fullmatch(sample[field]) is None:
            raise ValueError("missing_native_scoreboard_source_bytes_hash:" + field)
    report = sample.get("score")
    if not isinstance(report, dict):
        raise ValueError("missing_frozen_probability_score")
    probs, goals, actual = (report.get("frozen_probabilities"),
                            report.get("actual_goals"), report.get("actual_direction"))
    if not _valid_frozen_probability_mass(probs):
        raise ValueError("invalid_frozen_three_way_probabilities")
    if (not isinstance(goals, dict) or set(goals) != {"home", "away"}
            or any(type(goals[k]) is not int or not 0 <= goals[k] <= 50
                   for k in ("home", "away"))):
        raise ValueError("invalid_raw_final_goals")
    expected = "H" if goals["home"] > goals["away"] else "A" if goals["home"] < goals["away"] else "D"
    if actual != expected:
        raise ValueError("direction_not_same_as_final_goals")
    logloss = -math.log(max(probs[actual], 1e-15))
    brier = sum((probs[k] - (k == actual)) ** 2 for k in SIDES)
    winner = max(SIDES, key=lambda side: probs[side]) == actual
    if (type(report.get("top_choice_correct")) is not bool
            or report["top_choice_correct"] is not winner
            or any(type(report.get(k)) not in (int, float) or not math.isfinite(report[k])
                   for k in ("log_loss", "multiclass_brier"))
            or abs(report["log_loss"] - logloss) > 1e-8
            or abs(report["multiclass_brier"] - brier) > 1e-8):
        raise ValueError("inconsistent_research_score_formula")
    return {"actual": actual, "correct": winner,
            "log_loss": logloss, "brier": brier}


def evaluate_unique_forward_cohort(registry, reports_by_run, *, selected_run_ids):
    """One earliest freeze per unique ESPN fixture, with NO backfill from later runs."""
    runs = _registry_runs(registry)
    if (not isinstance(selected_run_ids, list) or not isinstance(reports_by_run, dict)
            or any(not isinstance(s, str) for s in selected_run_ids)
            or len(selected_run_ids) != len(set(selected_run_ids))
            or any(_run_id(s) not in runs for s in selected_run_ids)
            or any(s not in selected_run_ids for s in reports_by_run)):
        raise ValueError("selected_runs_not_an_exact_registry_subset")
    owners = {}
    for rid, row in sorted(runs.items(), key=lambda z: (z[1]["when"], int(z[0]))):
        for mid in row["ids"]:
            owners.setdefault(mid, rid)
    candidates = set()
    for rid in selected_run_ids:
        candidates.update(runs[rid]["ids"])
    outcomes, errors = {}, {}
    for rid, doc in reports_by_run.items():
        if (not isinstance(doc, dict) or str(doc.get("forward_run_id")) != rid
                or doc.get("status") != "REAL_ESPN_POSTMATCH_RESEARCH_NOT_PRODUCTION"
                or doc.get("production_ready") is not False
                or doc.get("official_m100_release_gate_changed") is not False
                or doc.get("official_m100_scored") != 0
                or doc.get("publisher_identity_authenticated") is not False
                or doc.get("source_timestamps_independently_attested") is not False
                or doc.get("independent_untouched_holdout_verified") is not False
                or doc.get("frozen_index_sha256") != runs[rid]["sha"]):
            raise ValueError("unbound_or_production_postmatch_run_report")
        entries = doc.get("fixtures")
        if (not isinstance(entries, list)
                or doc.get("total_frozen") != len(runs[rid]["ids"])
                or len(entries) != len(runs[rid]["ids"])
                or any(not isinstance(e, dict) for e in entries)
                or len(set(e.get("match_id") for e in entries)) != len(entries)
                or {e.get("match_id") for e in entries} != set(runs[rid]["ids"])):
            raise ValueError("altered_postmatch_frozen_fixture_set")
        for sample in entries:
            mid = sample["match_id"]
            if sample.get("status") == SCORED_STATUS:
                try:
                    outcomes[(rid, mid)] = _score(sample, mid)
                except (ValueError, TypeError, KeyError) as exc:
                    errors[(rid, mid)] = str(exc)
            elif sample.get("status") in (
                "AWAITING_POSSIBLE_FULL_TIME", "POSTMATCH_EVIDENCE_PENDING",
                "OUTCOME_OR_FROZEN_EVIDENCE_BLOCKED", "NOT_SCORED",
            ):
                errors[(rid, mid)] = sample["status"]
            else:
                raise ValueError("unknown_postmatch_case_status")

    distinct = []
    excluded = 0
    scored = []
    for mid in sorted(candidates):
        primary = owners[mid]
        excluded += sum(mid in runs[r]["ids"] for r in selected_run_ids) - 1
        if primary not in selected_run_ids:
            state, reason = "UNRESOLVED_PRIMARY_FREEZE", "earliest_run_outside_selected_window"
        elif primary not in reports_by_run:
            state, reason = "UNRESOLVED_PRIMARY_FREEZE", "earliest_run_artifact_or_review_missing"
        elif (primary, mid) not in outcomes:
            state, reason = "UNRESOLVED_PRIMARY_FREEZE", errors.get((primary, mid), "unverified_primary")
        else:
            state, reason = "RESEARCH_SCORE_RECALCULATED", None
            scored.append(outcomes[(primary, mid)])
        distinct.append({
            "match_id": mid, "earliest_declared_freeze_run": primary,
            "status": state, "reason": reason,
            "contributed_to_research_metrics": state == "RESEARCH_SCORE_RECALCULATED",
        })
    complete = bool(distinct) and len(scored) == len(distinct)
    metrics = None
    if complete:
        n = len(scored)
        metrics = {
            "unique_fixtures": n,
            "top_choice_accuracy": sum(x["correct"] for x in scored) / n,
            "log_loss": sum(x["log_loss"] for x in scored) / n,
            "multiclass_brier": sum(x["brier"] for x in scored) / n,
            "actual_HDA_counts": dict(Counter(x["actual"] for x in scored)),
            "independent_untouched_holdout_verified": False,
        }
    return {
        "status": STATUS,
        "research_registry_runs": len(runs),
        "selected_run_count": len(selected_run_ids),
        "reported_run_count": len(reports_by_run),
        "distinct_frozen_fixtures": len(distinct),
        "redundant_run_fixture_occurrences_excluded": excluded,
        "internally_consistent_native_source_research_scores": len(scored),
        "unresolved_distinct_fixtures": len(distinct) - len(scored),
        "all_distinct_fixtures_verified": complete,
        "descriptive_accuracy_only_if_all_distinct_complete": metrics,
        "unique_cases": distinct,
        "source_clock_authenticated": False,
        "source_publisher_authenticated": False,
        "out_of_sample_independence_verified": False,
        "official_release_gate_matches_scored": 0,
        "official_M100_accuracy_changed": False,
        "production_ready": False,
        "interpretation": "One earliest registered research freeze per ESPN fixture. Later versions never enlarge counts or replace a missing primary. Internally recomputed scores do not authenticate ESPN publisher, collection clocks, historical xG availability or an untouched out-of-sample cohort.",
    }
