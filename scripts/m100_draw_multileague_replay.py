"""M100 P0.3: all-five-league paired draw-replay integrity and scorecard.

Never select favorable leagues after seeing outcomes. This module aggregates
retrospective P0.2 research reports, never authorizes weights, live picks, or ROI.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from m100_multimarket_score_audit import (
    PROPER_SCORE_FIELDS, OPTIONAL_ASIAN_PROPER_FIELDS,
)
from scripts.m100_draw_real_archive_replay import analyze_draw_replay

LEAGUES = (
    "england_premier_league", "france_ligue_1", "germany_bundesliga",
    "italy_serie_a", "spain_la_liga",
)
MULTI_FIELDS = PROPER_SCORE_FIELDS + OPTIONAL_ASIAN_PROPER_FIELDS
ONE_X_TWO_FIELDS = ("log_loss", "multiclass_brier", "draw_binary_brier",
                    "top_choice_accuracy", "mean_draw_probability",
                    "actual_draw_fraction")
NONPROMOTION_STATUS = "RETROSPECTIVE_FIVE_LEAGUE_DRAW_DIAGNOSTIC_NOT_VALIDATED"


def _valid_sha(v):
    return (isinstance(v, str) and len(v) == 64
            and all(c in "0123456789abcdef" for c in v))


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def aggregate_five_leagues(reports):
    """Strict five-league census, same-fixture paired-score aggregate.

    An equal number of predictions is not proof of matched cohort identity.
    Exact per-league fixture hashes and count matches are required.
    """
    if (not isinstance(reports, list) or len(reports) != len(LEAGUES)
            or {r.get("league") for r in reports if isinstance(r, dict)} != set(LEAGUES)):
        raise ValueError("must_include_all_five_leagues_once")
    days, fingerprint_components = set(), []
    counts = []
    one_x_two_by_variant = {"baseline": {}, "draw_challenger": {}}
    multiple_by_variant = {"baseline": {}, "draw_challenger": {}}
    per_league, fit_cases = {}, 0
    for r in sorted(reports, key=lambda item: item["league"]):
        lg = r["league"]
        cal = r.get("calibration")
        cards = r.get("multimarket_scorecards")
        gen = r.get("archive_candidate_generation")
        if (r.get("status") != "RETROSPECTIVE_DRAW_FULL_MARKET_REPLAY_NOT_LIVE_VALIDATION"
                or r.get("production_ready") is not False
                or r.get("model_promoted") is not False
                or r.get("model_weights_modified") is not False
                or r.get("full_frozen_forward_validation") is not False
                or r.get("source_publication_clocks_independently_verified") is not False
                or not isinstance(cal, dict) or not isinstance(cards, dict)
                or not isinstance(gen, dict)):
            raise ValueError("upstream_replay_not_an_unpromoted_research_report")
        if (cal.get("status") != "CHRONOLOGICAL_DRAW_RESEARCH_CHALLENGER_ONLY"
                or cal.get("competition") != lg
                or cal.get("model_promoted") is not False
                or cal.get("production_ready") is not False
                or cal.get("fit_cases", 0) < 60):
            raise ValueError("invalid_or_unpaired_prior_fit")
        date_tuple = tuple(r.get(k) for k in (
            "history_start", "calibration_start", "evaluation_start", "evaluation_end"))
        if any(not isinstance(v, str) for v in date_tuple):
            raise ValueError("missing_replay_period")
        days.add(date_tuple)
        n = r.get("scored_evaluation_matches")
        if type(n) is not int or n < 60 or cal.get("evaluation_cases") != n:
            raise ValueError("invalid_league_evaluation_denominator")
        counts.append(n)
        fit_cases += cal["fit_cases"]
        if set(cards) != {"baseline", "draw_challenger"}:
            raise ValueError("incomplete_multimarket_scorecards")
        left, right = cards["baseline"], cards["draw_challenger"]
        if (not isinstance(left, dict) or not isinstance(right, dict)
                or left.get("matches") != n or right.get("matches") != n
                or not _valid_sha(left.get("fixture_identity_sha256"))
                or left["fixture_identity_sha256"] != right.get("fixture_identity_sha256")):
            raise ValueError("fixture_mismatch_or_missing_identity_hash")
        fingerprint_components.append((lg, n, left["fixture_identity_sha256"]))
        expected = cal.get("evaluation_baseline"), cal.get("evaluation_challenger")
        for label, summary in zip(("baseline", "draw_challenger"), expected):
            if not isinstance(summary, dict) or summary.get("cases") != n:
                raise ValueError("wrong_1x2_evaluation_fixture_denominator")
            for field in ONE_X_TWO_FIELDS:
                if not _number(summary.get(field)):
                    raise ValueError("incomplete_1x2_proper_score_fields")
            for field in MULTI_FIELDS:
                if not _number(cards[label].get(field)):
                    raise ValueError("incomplete_multimarket_proper_score_fields")
            one_x_two_by_variant[label][lg] = summary
            multiple_by_variant[label][lg] = cards[label]
        candidate = r.get("paired_multimarket_comparison")
        if (not isinstance(candidate, dict)
                or candidate.get("fixture_identity_matched") is not True
                or candidate.get("asian_proper_scores_included") is not True
                or candidate.get("paired_fixture_count") != n
                or candidate.get("fixture_identity_sha256") != left["fixture_identity_sha256"]
                or candidate.get("production_promotion_authorized") is not False):
            raise ValueError("upstream_multimarket_comparison_not_paired")
        computed_deltas = {field: round(right[field]-left[field], 6)
                           for field in MULTI_FIELDS}
        if (candidate.get("candidate_minus_reference") != computed_deltas
                or set(candidate.get("improved_proper_scores", [])) !=
                   {field for field, value in computed_deltas.items() if value < 0}
                or set(candidate.get("worsened_proper_scores", [])) !=
                   {field for field, value in computed_deltas.items() if value > 0}):
            raise ValueError("stale_or_inconsistent_league_multimarket_deltas")
        per_league[lg] = {
            "fit_cases": cal["fit_cases"], "evaluated_cases": n,
            "selected_draw_log_odds_shift": cal["selected_log_odds_shift"],
            "eval_log_loss_baseline": expected[0]["log_loss"],
            "eval_log_loss_challenger": expected[1]["log_loss"],
            "eval_log_loss_delta_challenger_minus_baseline": round(
                expected[1]["log_loss"] - expected[0]["log_loss"], 8),
            "draw_observed_count": expected[0]["actual_draw_count"],
            "baseline_draw_choices": expected[0]["selected_draw_count"],
            "challenger_draw_choices": expected[1]["selected_draw_count"],
            "multimarket_worsened_fields": candidate["worsened_proper_scores"],
            "multimarket_improved_fields": candidate["improved_proper_scores"],
            "historical_archive_not_source_time_attested": True,
        }
    if len(days) != 1:
        raise ValueError("selectively_mismatched_league_dates")
    n = sum(counts)
    def combine(by_variant, fields):
        return {key: {field: round(math.fsum(
            by_variant[key][lg][field] * per_league[lg]["evaluated_cases"]
            for lg in LEAGUES) / n, 8) for field in fields}
            for key in ("baseline", "draw_challenger")}
    p = combine(one_x_two_by_variant, ONE_X_TWO_FIELDS)
    m = combine(multiple_by_variant, MULTI_FIELDS)
    deltas_1x2 = {field: round(p["draw_challenger"][field]-p["baseline"][field], 8)
                  for field in ONE_X_TWO_FIELDS}
    deltas_multiple = {field: round(m["draw_challenger"][field]-m["baseline"][field], 8)
                       for field in MULTI_FIELDS}
    any_league_worse = any(
        per_league[lg]["eval_log_loss_delta_challenger_minus_baseline"] > 1e-8
        for lg in LEAGUES)
    any_market_worse = any(v > 1e-8 for v in deltas_multiple.values())
    return {
        "status": NONPROMOTION_STATUS,
        "cohort_policy": "MANDATORY_ALL_FIVE_LEAGUES_NO_CHERRY_PICK",
        "period": dict(zip(("history_start", "calibration_start",
                            "evaluation_start", "evaluation_end"), next(iter(days)))),
        "leagues": list(LEAGUES), "league_count": len(LEAGUES),
        "fit_cases_total": fit_cases, "scored_evaluation_matches_total": n,
        "weighted_1x2": p, "weighted_multimarket_proper_scores": m,
        "weighted_1x2_delta": deltas_1x2, "weighted_multimarket_delta": deltas_multiple,
        "any_league_log_loss_worsened": any_league_worse,
        "any_multimarket_proper_score_worsened": any_market_worse,
        "all_leagues_and_markets_research_nonworsening": (
            not any_league_worse and not any_market_worse
            and deltas_1x2["log_loss"] <= 1e-8),
        "per_league": per_league,
        "paired_fixture_bundle_sha256": hashlib.sha256(
            json.dumps(fingerprint_components, separators=(",", ":"), ensure_ascii=False)
            .encode("utf-8")).hexdigest(),
        "original_archive_source_times_authenticated": False,
        "true_untouched_holdout_verified": False,
        "live_market_prices_used": False, "lineup_feature_used": False,
        "official_model_accuracy_reported": False,
        "model_weights_modified": False, "model_promoted": False,
        "production_ready": False,
        "interpretation": "Historical calendar-only replay, not a trustworthy as-of-time "
                          "betting forecast. Holdout inspected; no promotion even if all "
                          "metrics appear to improve.",
    }


def analyze_all_five(rows, *, history_start="2022-08-01",
                     calibration_start="2024-08-01",
                     evaluation_start="2025-08-01", evaluation_end="2026-07-31",
                     max_evaluated=2000):
    reports = []
    for league in LEAGUES:
        reports.append(analyze_draw_replay(
            rows, league=league, history_start=history_start,
            calibration_start=calibration_start, evaluation_start=evaluation_start,
            evaluation_end=evaluation_end, max_evaluated=max_evaluated))
    return aggregate_five_leagues(reports)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(
        "data/matches/understat_xg_2018_2026.jsonl"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        raw = args.input.read_bytes()
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        report = analyze_all_five(rows)
        report["original_archive_sha256"] = hashlib.sha256(raw).hexdigest()
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
        print(json.dumps({
            "status": report["status"],
            "fit_cases_total": report["fit_cases_total"],
            "scored_evaluation_matches_total": report["scored_evaluation_matches_total"],
            "all_leagues_and_markets_research_nonworsening":
                report["all_leagues_and_markets_research_nonworsening"],
            "production_ready": False,
        }))
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("FIVE_LEAGUE_REPLAY_BLOCKED:" + str(exc)[:300], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
