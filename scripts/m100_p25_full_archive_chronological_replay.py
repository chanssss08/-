"""P2.5 five-league chronological challenger screen from real archived source bytes.

The same original 45-body, 14,635-row gate as P2.2 and P2.3 must pass.
The newer time split examines already-known historical outcomes; it is not
a new untouched/live validation or permission to change M100 parameters.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_p22_three_model_full_archive_replay import run_original_source_verified
from scripts.m100_p23_full_archive_tail_replay import verify_p23_same_fixture_report
from scripts.m100_p23_reliability_tail_audit import CANDIDATES, PERIODS


def verify_p25_same_fixture_report(report):
    """Reject denominator or metric drift versus source-verified P2.2/P2.3."""
    verify_p23_same_fixture_report(report)
    candidate = report.get("p25_chronological_challenger_gate")
    p23 = report["p23_goal_tail_reliability"]
    n = report["total_same_fixture_matched_forecasts"]
    if (not isinstance(candidate, dict)
            or candidate.get("status") != "P25_CHRONOLOGICAL_THREE_MODEL_RESEARCH_ONLY"
            or candidate.get("fixtures") != n
            or candidate.get("fixtures_reconciled") != n
            or candidate.get("predeclared_candidates") != list(CANDIDATES)
            or candidate.get("training_selection_only_uses_2024_25") is not True
            or candidate.get("production_ready") is not False
            or candidate.get("selection_recommendation") != "NO_CALL"
            or candidate.get("retrained_goal_rates_or_weights") is not False
            or candidate.get("chosen_candidate_deployed") is not False
            or not isinstance(candidate.get("by_period"), dict)
            or set(candidate["by_period"]) != set(PERIODS)):
        raise ValueError("invalid_p25_full_matched_temporal_audit")
    total = 0
    for period in PERIODS:
        old = p23["by_period"][period]
        new = candidate["by_period"][period]
        if (new.get("fixtures") != old["fixtures"]
                or set(new.get("scorecards", {})) != set(CANDIDATES)):
            raise ValueError("p25_p23_period_or_candidate_denominator_disagrees:" + period)
        total += new["fixtures"]
        for model in CANDIDATES:
            older = old["scorecards"][model]["proper_score_metrics"]
            newer = new["scorecards"][model]["metrics"]
            for p25_metric, p23_metric in (
                    ("1x2_log_loss", "1x2_log_loss"),
                    ("1x2_brier", "1x2_multiclass_brier")):
                a, b = newer[p25_metric], older[p23_metric]
                if (type(a) not in (int, float)
                        or not math.isfinite(a)
                        or abs(a - b) > 2e-8):
                    raise ValueError("p25_p23_matched_probability_score_disagrees:"
                                     + period + ":" + model + ":" + p25_metric)
    if total != n:
        raise ValueError("p25_p23_cross_period_fixture_count_mismatch")
    return {
        "status": "P25_CHRONOLOGICAL_GATE_PAIRED_WITH_SOURCE_VERIFIED_P23",
        "reconciled_fixtures": n,
        "historical_2024_25_train_only_chosen_model":
            candidate["training_selected_candidate"],
        "all_three_periods_and_candidates_reconciled": True,
        "upstream_original_prematch_source_time_verified": False,
        "selection_recommendation": "NO_CALL",
        "production_ready": False,
    }



def verify_p26_same_fixture_report(report):
    """Require source-bound P2.5 and unchanged matched 1X2 proper scores."""
    verify_p25_same_fixture_report(report)
    newer = report.get("p26_direction_bias_audit")
    older = report["p25_chronological_challenger_gate"]
    n = report["total_same_fixture_matched_forecasts"]
    if (not isinstance(newer, dict)
            or newer.get("status") != "P26_DIRECTION_CLASS_AND_MARGIN_BIAS_RESEARCH_ONLY"
            or newer.get("fixtures") != n
            or newer.get("same_fixture_ids_sha256") != older["same_fixture_ids_sha256"]
            or newer.get("candidate_changed") is not False
            or newer.get("original_goal_matrix_and_market_probabilities_unchanged") is not True
            or newer.get("source_prematch_publication_authenticated") is not False
            or newer.get("genuine_forward_validation_passed") is not False
            or newer.get("production_ready") is not False
            or newer.get("selection_recommendation") != "NO_CALL"
            or not isinstance(newer.get("periods"), dict)
            or set(newer["periods"]) != set(PERIODS)):
        raise ValueError("invalid_p26_original_probability_reconciliation")
    total = 0
    for period in PERIODS:
        a = newer["periods"][period]
        b = older["by_period"][period]
        if (a.get("fixtures") != b["fixtures"]
                or not isinstance(a.get("candidates"), dict)
                or set(a["candidates"]) != set(CANDIDATES)):
            raise ValueError("p26_period_denominator_or_candidate_mismatch:" + period)
        total += a["fixtures"]
        for candidate in CANDIDATES:
            card, original = a["candidates"][candidate], b["scorecards"][candidate]
            for now, before in (("one_x_two_log_loss", "1x2_log_loss"),
                                ("one_x_two_brier", "1x2_brier")):
                actual, expected = card.get(now), original["metrics"][before]
                if (type(actual) not in (int, float) or not math.isfinite(actual)
                        or abs(actual - expected) > 2e-8):
                    raise ValueError("p26_original_p25_proper_score_mismatch:" +
                                     period + ":" + candidate + ":" + now)
            if card.get("fixtures") != a["fixtures"]:
                raise ValueError("p26_candidate_fixtures_not_reconciled")
    if total != n:
        raise ValueError("p26_period_fixture_total_mismatch")
    return {"status": "P26_DIRECTION_AUDIT_RECONCILED_WITH_SOURCE_VERIFIED_P25",
            "reconciled_fixtures": n, "original_probabilities_unchanged": True,
            "production_ready": False, "selection_recommendation": "NO_CALL"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--include-p26-bias", action="store_true",
                        help="opt-in 1X2 direction/margin cohort audit, research only")
    args = parser.parse_args(argv)
    if args.output.exists():
        print("P25_REFUSES_TO_OVERWRITE_HISTORICAL_AUDIT", file=sys.stderr)
        return 2
    try:
        report = run_original_source_verified(
            args.data_root,
            include_p23_tail_audit=True,
            include_p25_temporal_audit=True,
            include_p26_direction_bias=args.include_p26_bias)
        report["p25_cross_report_reconciliation"] = (
            verify_p25_same_fixture_report(report))
        if args.include_p26_bias:
            report["p26_cross_report_reconciliation"] = (
                verify_p26_same_fixture_report(report))
        report["historical_time_split_is_not_an_untouched_prospective_cohort"] = True
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("P25_FULL_ORIGINAL_SOURCE_REPLAY_BLOCKED:" + str(exc)[:350],
              file=sys.stderr)
        return 2
    print(json.dumps({
        "status": report["p25_chronological_challenger_gate"]["status"],
        "scored_fixtures": report["total_same_fixture_matched_forecasts"],
        "cross_report": report["p25_cross_report_reconciliation"]["status"],
        "training_candidate": report["p25_chronological_challenger_gate"][
            "training_selected_candidate"],
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
        "p26_opt_in_research_status": (
            report.get("p26_cross_report_reconciliation", {}).get("status")
            if args.include_p26_bias else "NOT_REQUESTED"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
