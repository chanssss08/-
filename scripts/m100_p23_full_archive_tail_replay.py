"""P2.3 full historical archive 1X2 reliability and 4+/5+/6+/8+ goals.

Launch the P2.2 *original 45-body source-verified Python* runner with the
predeclared P2.3 probability export. Report always stays research-only.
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
from scripts.m100_p23_reliability_tail_audit import CANDIDATES


def verify_p23_same_fixture_report(report):
    """Cross-rebuild 1X2 and O/U/BTTS scores from P2.2 *on the same cases*."""
    if (not isinstance(report, dict)
            or report.get("status") !=
            "FIVE_LEAGUE_THREE_CANDIDATE_PAIRED_CALENDAR_RESEARCH_ONLY"
            or report.get("production_ready") is not False
            or report.get("selection_recommendation") != "NO_CALL"
            or report.get("verified_source_body_integrity_replay", {}).get(
                "archive_source_bodies") != 45):
        raise ValueError("full_source_verified_p22_audit_required")
    tail = report.get("p23_goal_tail_reliability")
    n = report.get("total_same_fixture_matched_forecasts")
    base = report.get("pooled_proper_scores_and_direction_accuracy")
    if (not isinstance(tail, dict)
            or tail.get("status") !=
            "P23_FIVE_LEAGUE_RELIABILITY_AND_GOAL_TAIL_RESEARCH_ONLY"
            or type(n) is not int or n < 200
            or tail.get("fixtures") != n
            or tail.get("production_ready") is not False
            or not isinstance(base, dict)
            or set(base) != set(CANDIDATES)
            or set(tail.get("pooled", {})) != set(CANDIDATES)):
        raise ValueError("missing_or_unpaired_p23_reliability_scorecard")
    fields = (("1x2_log_loss", "log_loss"),
              ("1x2_multiclass_brier", "multiclass_brier"),
              ("over_2_5", "over_2_5_brier"),
              ("over_3_5", "over_3_5_brier"),
              ("btts_yes", "btts_brier"))
    for v in CANDIDATES:
        if base[v].get("matches") != n:
            raise ValueError("p22_p23_matched_candidate_denominator_mismatch")
        cards = tail["pooled"][v]
        for independent, existing in fields:
            if independent in ("over_2_5", "over_3_5", "btts_yes"):
                observed = cards["total_goal_events"][independent]["brier"]
            else:
                observed = cards["proper_score_metrics"][independent]
            expected = base[v][existing]
            if (type(expected) not in (float, int) or
                    not math.isfinite(expected) or
                    abs(expected - observed) > .000002):
                raise ValueError("p23_reliability_disagrees_with_p22_same_fixture_scores:"
                                 + v + ":" + existing)
    return {
        "status": "P23_NEW_GOAL_TAIL_SCORECARDS_PAIRED_WITH_P22",
        "compared_matches": n,
        "models": list(CANDIDATES),
        "same_fixture_1x2_ou_btts_rebuilt": True,
        "actual_goal_tail_probability_calibrated_for_live_matches": False,
        "weights_updated": False,
        "production_ready": False, "selection_recommendation": "NO_CALL",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("P23_REFUSES_TO_OVERWRITE_ORIGINAL_RESULT", file=sys.stderr)
        return 2
    try:
        report = run_original_source_verified(
            args.data_root, include_p23_tail_audit=True)
        report["p23_cross_report_reconciliation"] = (
            verify_p23_same_fixture_report(report))
        report["p23_tail_audit_is_an_opt_in_research_extension"] = True
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("P23_REQUIRED_UNCOMPROMISED_ARCHIVE_REPLAY_BLOCKED:"
              + str(exc)[:300], file=sys.stderr)
        return 2
    print(json.dumps({
        "status": report["p23_goal_tail_reliability"]["status"],
        "paired": report["total_same_fixture_matched_forecasts"],
        "cross_report": report["p23_cross_report_reconciliation"]["status"],
        "source_publication_clock_verified": False,
        "new_independent_forward_accuracy_certified": False,
        "production_ready": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
