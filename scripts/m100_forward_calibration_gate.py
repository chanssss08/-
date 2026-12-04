"""M100 prospective research scoring and calibration evidence, without cherry-picking.

Works ONLY from original per-run research postmatch review records matched to
the complete earliest-frozen-match registry. No outcome, probability, score
or performance statistic can be reported for a partially unresolved cohort.
Once COMPLETE, retrospective descriptive scores are permitted but still NOT
independent OOS validation. Reliability bins additionally require >=100 unique
completed earliest-frozen fixtures and >=10 cases per occupied confidence bin.

The original publisher response bytes and frozen model source are NOT
reopened by this compact diagnostic. All source clocks are declarations.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_forward_scorecard_health import audit as audit_health
from scripts.m100_unique_forward_cohort import (
    _registry_runs, _score, evaluate_unique_forward_cohort, SCORED_STATUS,
    SIDES,
)

BINS = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
MIN_CALIBRATION_N = 100
MIN_OCCUPIED_BIN_N = 10


def _same_numeric_report(expected, claimed):
    """Reject a claimed cohort score not matching its original scored cases."""
    if not isinstance(expected, dict) or not isinstance(claimed, dict):
        return False
    if set(expected) != set(claimed):
        return False
    for key, val in expected.items():
        other = claimed[key]
        if type(val) in (int, float):
            if type(other) not in (int, float) or not math.isfinite(other):
                return False
            if abs(val - other) > 1e-12:
                return False
        elif val != other:
            return False
    return True


def _confidence_bins(cases):
    buckets = [[] for _ in range(len(BINS) - 1)]
    for item in cases:
        probs = item["probabilities"]
        confidence = max(probs[k] for k in SIDES)
        index = min(int(confidence * 5), 4)
        buckets[index].append((confidence, item["correct"]))
    bins, ece = [], 0.0
    robust = all(not cases_in_bin or len(cases_in_bin) >= MIN_OCCUPIED_BIN_N
                 for cases_in_bin in buckets)
    for i, rows in enumerate(buckets):
        n = len(rows)
        confidence = sum(c for c, _ in rows) / n if n else None
        hit = sum(x for _, x in rows) / n if n else None
        if n:
            ece += n / len(cases) * abs(confidence - hit)
        bins.append({
            "lower_inclusive": BINS[i], "upper_inclusive": BINS[i+1],
            "observations": n, "mean_frozen_top_probability": confidence,
            "observed_top_choice_frequency": hit,
            "minimum_bin_sample_met": n >= MIN_OCCUPIED_BIN_N,
        })
    return robust, bins, ece if robust else None


def audit(registry, summary, original_reviews, *, min_calibration_n=MIN_CALIBRATION_N):
    """Return either complete research-only metrics or explicit blockers."""
    if type(min_calibration_n) is not int or min_calibration_n < 30:
        raise ValueError("invalid_calibration_sample_requirement")
    health = audit_health(registry, summary)
    runs = _registry_runs(registry)
    selected = summary.get("selected_run_ids")
    if (not isinstance(selected, list)
            or not isinstance(original_reviews, dict)
            or any(rid not in selected or rid not in runs for rid in original_reviews)):
        raise ValueError("unbound_or_unselected_original_review")
    summary_reports = {str(r["forward_run_id"]): r for r in summary["reports"]}
    if set(original_reviews) != set(summary_reports):
        raise ValueError("raw_review_presence_disagrees_with_published_report")
    for rid, review in original_reviews.items():
        if not isinstance(review, dict):
            raise ValueError("invalid_original_review_object")
        report = summary_reports[rid]
        if (review.get("frozen_index_sha256") != runs[rid]["sha"]
                or review.get("total_frozen") != report["total_frozen"]
                or review.get("research_scored") != report["research_scored"]
                or review.get("unresolved_frozen") != report["unresolved_frozen"]
                or review.get("all_frozen_matches_scored") is not report["all_frozen_matches_scored"]):
            raise ValueError("raw_run_review_counts_disagree_with_published_summary")

    recomputed = evaluate_unique_forward_cohort(
        registry, original_reviews, selected_run_ids=selected)
    declared = summary["distinct_fixture_research_diagnostic"]
    # The repository registry can grow after an older review was generated.
    # A newly registered primary fixture is a denominator gap, not fabricated
    # review evidence. audit_health already ensures the old count cannot be
    # greater than the current registry; compare the selected frozen cases
    # exactly and withhold all performance metrics until the full registry
    # has been reviewed.
    for key in ("status", "selected_run_count",
                "reported_run_count", "distinct_frozen_fixtures",
                "redundant_run_fixture_occurrences_excluded",
                "internally_consistent_native_source_research_scores",
                "unresolved_distinct_fixtures", "all_distinct_fixtures_verified",
                "unique_cases", "production_ready",
                "official_M100_accuracy_changed"):
        if recomputed.get(key) != declared.get(key):
            raise ValueError("research_unique_fixture_summary_not_reproducible:" + key)
    if (recomputed["descriptive_accuracy_only_if_all_distinct_complete"] is None
            and declared.get("descriptive_accuracy_only_if_all_distinct_complete") is not None):
        raise ValueError("fabricated_partial_cohort_score")
    if recomputed["descriptive_accuracy_only_if_all_distinct_complete"] is not None:
        if not _same_numeric_report(
            recomputed["descriptive_accuracy_only_if_all_distinct_complete"],
            declared.get("descriptive_accuracy_only_if_all_distinct_complete")):
            raise ValueError("frozen_metric_summary_not_reproducible")

    owners = {}
    for rid, run in sorted(runs.items(), key=lambda x: (x[1]["when"], int(x[0]))):
        for mid in run["ids"]:
            owners.setdefault(mid, rid)
    scored = []
    by_league = defaultdict(lambda: {"registered_unique": 0, "internally_scored": 0,
                                     "unresolved": 0})
    by_mid = {x["match_id"]: x for x in recomputed["unique_cases"]}
    for mid, primary in sorted(owners.items()):
        league = mid.split(":")[1]
        row = by_league[league]
        row["registered_unique"] += 1
        case = by_mid.get(mid)
        if (case is None or case["status"] != "RESEARCH_SCORE_RECALCULATED"
                or primary not in original_reviews):
            row["unresolved"] += 1
            continue
        review_cases = original_reviews[primary]["fixtures"]
        raw = next(x for x in review_cases if x["match_id"] == mid)
        checked = _score(raw, mid)
        scored.append({**checked,
                       "probabilities": dict(raw["score"]["frozen_probabilities"]),
                       "league": league, "match_id": mid})
        row["internally_scored"] += 1
    if sum(x["registered_unique"] for x in by_league.values()) != len(owners):
        raise ValueError("invalid_full_registry_league_denominators")
    complete = (len(owners) > 0 and len(scored) == len(owners)
                and health["full_distinct_fixture_owner_coverage_verified"]
                and health["all_selected_fixtures_scored"]
                and health["registered_fixtures_absent_from_review_selection"] == 0)
    # Do not reveal any hit-rate / log loss / Brier or calibration if even
    # one earliest-frozen unique fixture has not been source-scored.
    metrics = None
    calibration = None
    if complete:
        n = len(scored)
        metrics = {
            "unique_fixtures": n,
            "top_choice_accuracy": sum(s["correct"] for s in scored) / n,
            "mean_multiclass_brier": sum(s["brier"] for s in scored) / n,
            "mean_log_loss": sum(s["log_loss"] for s in scored) / n,
            "actual_HDA_counts": dict(sorted(Counter(s["actual"] for s in scored).items())),
            "uniform_1x2_reference_brier": 2 / 3,
            "uniform_1x2_reference_log_loss": math.log(3),
            "bookmaker_benchmark_authenticated": False,
            "production_ready": False,
        }
        # Check independent computed totals against the existing full-cohort
        # metrics before admitting them for research interpretation.
        published = recomputed["descriptive_accuracy_only_if_all_distinct_complete"]
        for our, previous in (
            ("top_choice_accuracy", "top_choice_accuracy"),
            ("mean_multiclass_brier", "multiclass_brier"),
            ("mean_log_loss", "log_loss"),
        ):
            if abs(metrics[our] - published[previous]) > 1e-12:
                raise ValueError("calibration_vs_original_cohort_score_disagrees")
        if n >= min_calibration_n:
            robust, bins, ece = _confidence_bins(scored)
            if robust:
                calibration = {
                    "status": "DESCRIPTIVE_CONFIDENCE_RELIABILITY_NOT_INDEPENDENT",
                    "confidence_bins": bins, "confidence_expected_calibration_error": ece,
                    "eligible_unique_fixtures": n, "training_or_reweighting_authorized": False,
                    "source_timestamp_authenticated": False,
                    "independent_holdout_verified": False,
                }
    return {
        "status": ("COMPLETE_RESEARCH_DESCRIPTIVE_NOT_PRODUCTION" if complete
                   else "INCOMPLETE_COHORT_METRICS_WITHHELD"),
        "registry_unique_fixtures": len(owners),
        "selected_unique_fixtures": health["selected_distinct_fixtures"],
        "internally_scored_earliest_fixtures": len(scored),
        "unresolved_registry_unique_fixtures": len(owners) - len(scored),
        "unselected_primary_freeze_runs": health["unreviewed_earliest_owner_runs"],
        "by_league": dict(sorted(by_league.items())),
        "all_registry_unique_earliest_fixtures_complete": complete,
        "overall_research_metrics": metrics,
        "confidence_reliability_diagnostic": calibration,
        "confidence_calibration_min_unique_fixtures": min_calibration_n,
        "confidence_calibration_min_occupied_bin_cases": MIN_OCCUPIED_BIN_N,
        "original_model_probability_bytes_rechecked": False,
        "original_scoreboard_response_bytes_rechecked": False,
        "earliest_run_file_sha_claims_validated_against_registry": True,
        "score_formulas_recomputed_from_bound_run_reviews": True,
        "independent_publisher_source_authenticated": False,
        "true_untouched_out_of_sample_verified": False,
        "official_M100_accuracy_changed": False,
        "production_ready": False,
        "interpretation": (
            "All unique earliest-registered freezes must be scored from original "
            "run-review evidence, with no substitution or partial selection. "
            "Missing or future outcomes suppress ALL performance metrics. Even "
            "complete research metrics and confidence bins are unauthenticated "
            "retrospective diagnostics, not official predictive accuracy, "
            "an untouched independent test or permission to optimize weights."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--review-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("refusing_to_overwrite_existing_calibration_audit", file=sys.stderr)
        return 2
    try:
        reg_raw, summary_raw = args.registry.read_bytes(), args.summary.read_bytes()
        registry, summary = json.loads(reg_raw), json.loads(summary_raw)
        raw_reviews = {}
        for r in summary.get("reports", []):
            rid = str(r["forward_run_id"])
            file = args.review_root / rid / "research_postmatch_review.json"
            if not file.is_file():
                raise ValueError("published_review_original_run_file_missing:" + rid)
            raw_reviews[rid] = json.loads(file.read_bytes())
        report = audit(registry, summary, raw_reviews)
        report["registry_sha256"] = hashlib.sha256(reg_raw).hexdigest()
        report["postmatch_summary_sha256"] = hashlib.sha256(summary_raw).hexdigest()
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({k: report[k] for k in (
            "status", "registry_unique_fixtures",
            "internally_scored_earliest_fixtures",
            "unresolved_registry_unique_fixtures",
            "confidence_reliability_diagnostic", "production_ready"
        )}, ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        print("FORWARD_CALIBRATION_GATE_BLOCKED: " + str(exc)[:245], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
