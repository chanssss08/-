"""Score only source-reverified M100 earliest-frozen observed research cases.

The early subset is selected by outcome availability and must never be used as
the official 34-match forward accuracy rate, model optimization, or production
release evidence. All scores are bound to original ESPN and frozen model bytes.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_cold_revalidate_outcomes import verify as cold_verify
from scripts.m100_first_confirmed_outcome_ledger import _registry_owners, validate as ledger_validate

SIDES = ("H", "D", "A")
STATUS = "OBSERVED_SUBSET_PROPER_SCORES_EXPLORATORY_NOT_ACCURACY"
UNIFORM_LOG_LOSS = math.log(3)
UNIFORM_BRIER = 2.0 / 3.0


def _mean(values):
    return math.fsum(values) / len(values) if values else None


def _summary(rows):
    if not rows:
        return {
            "observed": 0, "top_choice_correct": 0, "top_choice_rate": None,
            "log_loss": None, "brier_sum": None,
            "uniform_three_class_log_loss": None,
            "uniform_three_class_brier_sum": None,
            "model_minus_uniform_log_loss": None,
            "model_minus_uniform_brier_sum": None,
        }
    ll = _mean([row["log_loss"] for row in rows])
    brier = _mean([row["brier_sum"] for row in rows])
    return {
        "observed": len(rows),
        "top_choice_correct": sum(row["top_correct"] for row in rows),
        "top_choice_rate": sum(row["top_correct"] for row in rows) / len(rows),
        "log_loss": ll, "brier_sum": brier,
        "uniform_three_class_log_loss": UNIFORM_LOG_LOSS,
        "uniform_three_class_brier_sum": UNIFORM_BRIER,
        "model_minus_uniform_log_loss": ll - UNIFORM_LOG_LOSS,
        "model_minus_uniform_brier_sum": brier - UNIFORM_BRIER,
    }


def generate(registry, ledger, raw_index, frozen_index, *,
             raw_root, frozen_root):
    # Re-extract the exact first captured ESPN regulation score from its
    # content-addressed body+receipt and bind the original frozen probabilities.
    evidence = cold_verify(
        registry, ledger, raw_index, frozen_index,
        source_root=raw_root, frozen_root=frozen_root)
    counts = ledger_validate(registry, ledger)
    _, owners = _registry_owners(registry)
    if (evidence["native_response_frozen_identity_and_score_verified"] != len(ledger["cases"])
            or evidence["first_score_original_frozen_1x2_probabilities_rechecked"] != len(ledger["cases"])
            or counts["persistent_first_confirmed_score_references"] != len(ledger["cases"])
            or evidence["registered_distinct_fixtures"] != len(owners)):
        raise ValueError("original_first_result_evidence_incomplete_or_disagrees")
    observed = []
    grouped = defaultdict(list)
    for case in ledger["cases"]:
        mid, p, actual = (
            case["match_id"], case["original_frozen_probabilities"],
            case["actual_direction"])
        if set(p) != set(SIDES) or actual not in SIDES or owners[mid] != case["earliest_frozen_run"]:
            raise ValueError("invalid_first_frozen_observed_case")
        top = max(SIDES, key=lambda key: p[key])
        top_correct = top == actual
        brier = math.fsum((p[key] - (1 if key == actual else 0)) ** 2 for key in SIDES)
        ll = -math.log(max(p[actual], 1e-15))
        if (case.get("first_recomputed_top_choice_correct") is not top_correct
                or not math.isclose(case["first_recomputed_brier"], brier,
                                    rel_tol=1e-12, abs_tol=1e-12)
                or not math.isclose(case["first_recomputed_log_loss"], ll,
                                    rel_tol=1e-12, abs_tol=1e-12)):
            raise ValueError("recorded_first_score_metric_disagrees_with_original_probabilities:" + mid)
        row = {"top_correct": int(top_correct), "log_loss": ll, "brier_sum": brier}
        observed.append(row)
        grouped[mid.split(":")[1]].append(row)
    n = len(observed)
    registered_by_league = defaultdict(int)
    for mid in owners:
        registered_by_league[mid.split(":")[1]] += 1
    # Partial fixture outcomes are not a representative holdout. Deliberately
    # never set overall_accuracy or official_performance to a partial number.
    return {
        "status": STATUS,
        "full_cohort_distinct_fixtures": len(owners),
        "original_native_result_cases_reverified": n,
        "missing_or_unfinished_earliest_fixtures": len(owners) - n,
        "whole_cohort_completed": n == len(owners),
        "observed_subset_exploratory_only": _summary(observed),
        "by_league_exploratory_only": {
            k: {
                "registered": registered_by_league[k],
                "unobserved": registered_by_league[k] - len(grouped[k]),
                **_summary(grouped[k]),
            } for k in sorted(registered_by_league)
        },
        "uniform_reference_only_not_market_or_calibrated_benchmark": True,
        "retrospectively_selected_by_result_availability": True,
        "first_score_raw_espn_and_original_frozen_probabilities_verified": True,
        "selection_bias_unresolved": n != len(owners),
        "confidence_intervals_authorized": False,
        "model_weight_optimization_authorized": False,
        "official_M100_accuracy": None,
        "official_M100_calibration": None,
        "independent_publisher_clock_authenticated": False,
        "untouched_prospective_holdout_authenticated": False,
        "production_ready": False,
        "interpretation": (
            "Diagnostic proper scores only for earliest-frozen fixtures with "
            "retained original native regulation outcomes. Partly observed "
            "fixtures are not a random sample: these numbers are not official "
            "M100 accuracy, a calibrated comparison, or evidence to optimize "
            "weights. Uniform 1/3 is only a reference, not a validated baseline."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("registry", "ledger", "source-index", "frozen-index",
                 "source-root", "frozen-root", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("refusing_to_overwrite_partial_research_diagnostic", file=sys.stderr)
        return 2
    try:
        docs = [json.loads(getattr(args, name).read_bytes())
                for name in ("registry", "ledger", "source_index", "frozen_index")]
        result = generate(
            *docs, raw_root=args.source_root, frozen_root=args.frozen_root)
        args.output.write_text(
            json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({
            "status": result["status"],
            "observed": result["original_native_result_cases_reverified"],
            "registered": result["full_cohort_distinct_fixtures"],
            "official_accuracy": result["official_M100_accuracy"],
            "production_ready": False,
        }))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("PARTIAL_FORWARD_PROPER_SCORE_DIAGNOSTIC_BLOCKED: " + str(exc)[:300],
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
