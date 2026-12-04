"""M100 P0.2: real Understat archive draw-challenger retrospective replay.

Fits only on earlier *calendar* fixtures; evaluates baseline and candidate
on exact same later fixtures, using identical score-matrix proper scores
(1X2 / exact score / O-U / BTTS / Asian quarterlines).
Original Understat archive was acquired retrospectively: NOT a trusted live
forecast, not a frozen prospectively authenticated benchmark.
"""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from m100_draw_challenger import reweight_draw_matrix
from m100_handicap_proper_scores import grade_handicap_settlements
from m100_multimarket_score_audit import (
    grade_score_matrix, summarize_score_grades, compare_multimarket_scorecards)
from m100_score_dependence import research_score_matrix
from scripts.m100_archive_challenger_benchmark import evaluate_archive
from scripts.m100_draw_calibration_challenger import evaluate_draw_challenger, _day

DEFAULT_ARCHIVE = "data/matches/understat_xg_2018_2026.jsonl"
DEFAULT_LEAGUE = "england_premier_league"


def _verify_replay_case(row, league):
    expected = {"match_id", "competition", "date", "actual", "model",
                "home_mean", "away_mean", "home_goals", "away_goals"}
    if not isinstance(row, dict) or set(row) != expected:
        raise ValueError("draw_replay_case_invalid_shape")
    if row["competition"] != league or not isinstance(row["match_id"], str) or not row["match_id"].startswith("understat:"):
        raise ValueError("draw_replay_wrong_fixture_identity")
    _day(row["date"])
    home, away = row["home_goals"], row["away_goals"]
    if any(type(n) is not int or not 0 <= n <= 50 for n in (home, away)):
        raise ValueError("draw_replay_invalid_final_score")
    actual = "H" if home > away else "A" if away > home else "D"
    if actual != row["actual"]:
        raise ValueError("draw_replay_actual_disagrees_with_score")
    home_mean, away_mean = row["home_mean"], row["away_mean"]
    matrix = research_score_matrix(home_mean, away_mean, variant="baseline")
    from model import from_score_matrix
    expected_probabilities = from_score_matrix(matrix)["probabilities"]
    given = row["model"]
    if (not isinstance(given, dict) or set(given) != {"H", "D", "A"}
            or any(type(given[k]) not in (int, float)
                   or not math.isfinite(given[k])
                   or abs(given[k] - expected_probabilities[k]) > 2e-6
                   for k in ("H", "D", "A"))):
        raise ValueError("replay_probabilities_not_from_original_score_matrix")
    return matrix


def analyze_draw_replay(rows, *, league=DEFAULT_LEAGUE,
                        history_start="2022-08-01",
                        calibration_start="2024-08-01",
                        evaluation_start="2025-08-01",
                        evaluation_end="2026-07-31",
                        max_evaluated=2000):
    """Compute a diagnostic only; never alter the official model or select ROI."""
    if (not isinstance(rows, list) or not rows or
            not all(type(v) is str for v in (league, history_start, calibration_start,
                                             evaluation_start, evaluation_end))):
        raise ValueError("invalid_replay_archive_or_dates")
    start, fit_start, split, end = map(_day, (history_start, calibration_start,
                                               evaluation_start, evaluation_end))
    if not start < fit_start < split <= end:
        raise ValueError("replay_dates_not_chronologically_ordered")
    if type(max_evaluated) is not int or not 120 <= max_evaluated <= 2000:
        raise ValueError("invalid_replay_max_evaluated")
    benchmark = evaluate_archive(
        rows, league=league, history_start=history_start,
        evaluation_start=calibration_start, evaluation_end=evaluation_end,
        max_evaluated=max_evaluated, variants=("baseline",),
        capture_draw_replay_rows=True)
    if benchmark["actual_compared_fixtures"] >= max_evaluated:
        raise ValueError("replay_fixture_cap_hit_cohort_may_be_truncated")
    replay = benchmark["draw_replay_rows"]
    if len(replay) != benchmark["actual_compared_fixtures"]:
        raise ValueError("replay_fixture_counts_differ")
    # Verify the case identity and original matrix before selecting an offset.
    seen = set()
    for row in replay:
        if row["match_id"] in seen:
            raise ValueError("repeated_replay_fixture")
        seen.add(row["match_id"])
        _verify_replay_case(row, league)
    fit_cases = [r for r in replay if r["date"] < evaluation_start]
    eval_cases = [r for r in replay if r["date"] >= evaluation_start]
    if len(fit_cases) + len(eval_cases) != len(replay):
        raise ValueError("replay_fixture_outside_declared_split")
    calibration_cases = [{k: row[k] for k in ("match_id", "competition", "date",
                                              "actual", "model")} for row in replay]
    calibration = evaluate_draw_challenger(
        calibration_cases, calibration_start=calibration_start,
        evaluation_start=evaluation_start, evaluation_end=evaluation_end)
    if (calibration["fit_cases"] != len(fit_cases)
            or calibration["evaluation_cases"] != len(eval_cases)):
        raise ValueError("fitted_and_multimarket_evaluation_cohorts_differ")
    offset = calibration["selected_log_odds_shift"]
    scored = []
    for row in eval_cases:
        base = _verify_replay_case(row, league)
        candidate = reweight_draw_matrix(base, offset)
        actual_home, actual_away = row["home_goals"], row["away_goals"]
        scored.append({"match_id": row["match_id"], "date": row["date"],
                       "multimarket": {
                           "baseline": {**grade_score_matrix(base, actual_home, actual_away),
                               **grade_handicap_settlements(base, actual_home, actual_away)},
                           "draw_challenger": {**grade_score_matrix(candidate, actual_home, actual_away),
                               **grade_handicap_settlements(candidate, actual_home, actual_away)},
                       }})
    if not scored:
        raise ValueError("no_chronological_evaluation_fixtures")
    scorecards = {name: summarize_score_grades(scored, name)
                  for name in ("baseline", "draw_challenger")}
    comparisons = compare_multimarket_scorecards(scorecards, "baseline")
    if (scorecards["baseline"]["fixture_identity_sha256"] !=
            scorecards["draw_challenger"]["fixture_identity_sha256"]):
        raise ValueError("mismatched_multimarket_fixture_identity")
    return {
        "status": "RETROSPECTIVE_DRAW_FULL_MARKET_REPLAY_NOT_LIVE_VALIDATION",
        "league": league, "history_start": history_start,
        "calibration_start": calibration_start, "evaluation_start": evaluation_start,
        "evaluation_end": evaluation_end,
        "calendar_prior_xg_only": True, "real_archive_source": "Understat",
        "archive_retrieved_after_historical_kickoffs": True,
        "source_publication_clocks_independently_verified": False,
        "full_frozen_forward_validation": False,
        "fit_and_evaluation_nonoverlapping": True,
        "exact_same_eval_fixtures_for_baseline_and_candidate": True,
        "archive_candidate_generation": {
            "status": benchmark["status"],
            "eligible_replay_rows": len(replay),
            "excluded": benchmark["excluded"],
            "calendar_prior_fixtures_sha256": benchmark["evaluated_fixture_id_sha256"],
            "source_timestamp_verified": False,
        },
        "calibration": calibration,
        "scored_evaluation_matches": len(scored),
        "multimarket_scorecards": scorecards,
        "paired_multimarket_comparison": comparisons["draw_challenger"],
        "research_broad_multimarket_improvement": comparisons["draw_challenger"][
            "research_broad_multimarket_improvement"],
        "market_prices_used": False, "lineup_inputs_used": False,
        "odds_or_roi_conclusions_supported": False,
        "model_promoted": False, "model_weights_modified": False,
        "production_ready": False,
        "warning": "Single-league historical replay, retrospective source availability; "
                   "any improvement is descriptive and cannot change M100 default."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(DEFAULT_ARCHIVE))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--league", default=DEFAULT_LEAGUE)
    parser.add_argument("--history-start", default="2022-08-01")
    parser.add_argument("--calibration-start", default="2024-08-01")
    parser.add_argument("--evaluation-start", default="2025-08-01")
    parser.add_argument("--evaluation-end", default="2026-07-31")
    parser.add_argument("--max-evaluated", type=int, default=2000)
    args = parser.parse_args(argv)
    try:
        raw = args.input.read_bytes()
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        report = analyze_draw_replay(
            rows, league=args.league, history_start=args.history_start,
            calibration_start=args.calibration_start,
            evaluation_start=args.evaluation_start, evaluation_end=args.evaluation_end,
            max_evaluated=args.max_evaluated)
        report["original_archive_sha256"] = hashlib.sha256(raw).hexdigest()
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        print(json.dumps({"status": report["status"],
                          "scored_evaluation_matches": report["scored_evaluation_matches"],
                          "selected_log_odds_shift": report["calibration"]["selected_log_odds_shift"],
                          "production_ready": False}))
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        print("DRAW_ARCHIVE_REPLAY_BLOCKED:" + str(exc)[:300], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
