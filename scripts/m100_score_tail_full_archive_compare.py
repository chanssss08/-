"""Five-league full-period paired M100 score-tail replay; research-only.

The opponent is the UNCHANGED original xG baseline, not a different rate model.
Each candidate modifies only the conditional goal distribution under a
PREDECLARED, UNFITTED shared-tempo value 0.10 or 0.20. Never select from a
small remembered postmatch batch or promote a historical winner to production.
This is a past-calendar replay of Understat retrieved AFTER the old kickoffs.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_archive_challenger_benchmark import evaluate_archive

LEAGUES = (
    "england_premier_league", "spain_la_liga", "germany_bundesliga",
    "italy_serie_a", "france_ligue_1",
)
CANDIDATES = ("baseline", "shared_tempo_d10", "shared_tempo_d20")
DIRECTIONS = ("log_loss", "multiclass_brier", "single_choice_accuracy")
SCORE_EVENTS = (
    "scoreline_log_loss", "over_2_5_brier", "over_3_5_brier", "btts_brier",
    "predicted_draw_probability", "observed_draw",
    "asian_home_minus_1_brier", "asian_home_minus_0_25_brier",
    "asian_home_plus_0_25_brier", "asian_home_plus_1_brier",
)


def _weighted(leagues, section, model, key):
    numerator, denominator = [], 0
    for item in leagues.values():
        metrics = item[section][model]
        n, value = metrics["matches"], metrics[key]
        if (type(n) is not int or n < 1 or type(value) not in (int, float)
                or not math.isfinite(value)):
            raise ValueError("invalid_same_fixture_metric:" + model + ":" + key)
        numerator.append(n * value)
        denominator += n
    return round(math.fsum(numerator) / denominator, 8), denominator


def summarize_leagues(reports, *, source_sha256=None):
    if not isinstance(reports, dict) or set(reports) != set(LEAGUES):
        raise ValueError("full_five_league_coverage_required")
    if (source_sha256 is not None and
            (not isinstance(source_sha256, str)
             or len(source_sha256) != 64
             or any(x not in "0123456789abcdef" for x in source_sha256))):
        raise ValueError("invalid_original_archive_digest")
    count = 0
    league_stats, pooled = {}, {}
    for league in LEAGUES:
        item = reports[league]
        n = item.get("actual_compared_fixtures")
        if (type(n) is not int or n < 1 or n >= item.get("evaluation_sample_cap", 0)
                or item.get("selected_candidates_predeclared") != list(CANDIDATES)
                or item.get("same_fixtures_all_candidates") is not True
                or item.get("same_day_matches_excluded_from_features") is not True
                or item.get("dispersion_challengers_fitted_to_historical_outcomes") is not False
                or item.get("market_free_asian_handicap_proper_score_metrics_computed") is not True
                or item.get("model_weights_auto_updated") is not False
                or item.get("production_ready") is not False):
            raise ValueError("league_replay_unpaired_or_capped:" + league)
        if any(item.get(group, {}).get(candidate, {}).get("matches") != n
               for group in ("comparisons", "scoreline_totals_btts_comparisons")
               for candidate in CANDIDATES):
            raise ValueError("candidate_different_scored_denominator:" + league)
        hashes = {
            item["scoreline_totals_btts_comparisons"][candidate].get(
                "fixture_identity_sha256")
            for candidate in CANDIDATES}
        if len(hashes) != 1 or next(iter(hashes)) is None:
            raise ValueError("market_scorecards_have_different_fixture_ids")
        league_stats[league] = {
            "matched_retro_fixtures": n,
            "fixture_identity_sha256": item["evaluated_fixture_id_sha256"],
            "exclusions_full_cohort": item.get("excluded", {}),
            "calendar_year_class_scorecards": item.get("by_year", {}),
            "candidate_minus_baseline": item.get("delta_candidate_minus_baseline"),
            "research_1x2": item["comparisons"],
            "research_scoreline_ou_btts": item["scoreline_totals_btts_comparisons"],
            "relative_market_tradeoffs": item["relative_multimarket_tradeoffs"],
        }
        count += n
    for name in CANDIDATES:
        c = {}
        for section, fields, label in (
            ("comparisons", DIRECTIONS, "outcome_1x2"),
            ("scoreline_totals_btts_comparisons", SCORE_EVENTS,
             "scoreline_over_under_btts")):
            vals = {}
            for field in fields:
                v, n = _weighted(reports, section, name, field)
                if n != count:
                    raise ValueError("pooled_denominator_mismatch")
                vals[field] = v
            c[label] = vals
        pooled[name] = c
    paired = {}
    for name in CANDIDATES[1:]:
        paired[name] = {
            section: {k + "_candidate_minus_baseline":
                      round(pooled[name][section][k] - pooled["baseline"][section][k], 8)
                      for k in pooled["baseline"][section]}
            for section in ("outcome_1x2", "scoreline_over_under_btts")}
        paired[name]["no_auto_promotion_even_if_all_losses_improve"] = True
        paired[name]["comparisons_reuse_inspected_historical_sources"] = True
    return {
        "status": "FULL_AVAILABLE_FIVE_LEAGUE_SHARED_TEMPO_PAIRED_RESEARCH_ONLY",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "original_archive_sha256": source_sha256,
        "candidate_variants_predeclared": list(CANDIDATES),
        "candidate_shared_tempo_dispersion": {
            "shared_tempo_d10": 0.10, "shared_tempo_d20": 0.20},
        "all_candidates_using_unchanged_baseline_prior_xg": True,
        "total_matched_historical_fixtures": count,
        "not_a_fixed_twelve_or_nineteen_match_cohort": True,
        "same_fixtures_in_each_candidate": True,
        "quarter_and_whole_handicap_five_class_brier_included": True,
        "asian_lines_are_model_only_not_actual_market_quotes": True,
        "eligible_score_counts_by_competition": league_stats,
        "pooled_weighted_by_matched_fixture_count": pooled,
        "paired_candidate_minus_baseline": paired,
        "time_order_guarantee": "strictly earlier calendar day",
        "historical_xg_publication_times_authenticated_as_prematch": False,
        "original_bookmaker_opening_closing_prices_used": False,
        "actual_betting_roi_calculated": False,
        "dispersion_estimated_from_previous_chat_results": False,
        "untouched_out_of_sample_test_passed": False,
        "model_probabilities_or_coefficients_retrained": False,
        "production_ready": False,
        "interpretation": (
            "This pairs original baseline and each fixed shared-tempo goal "
            "model on identical eligible Understat archive fixtures in all "
            "five available leagues. Lower proper scores are favorable; "
            "top-choice accuracy is descriptive. It does not imply 1X2, "
            "Asian handicap, totals, scoreline value or independent "
            "forward calibration and authorizes no model promotion."),
    }


def run_archive(rows, *, history_start="2022-08-01",
                evaluation_start="2024-08-01", evaluation_end="2026-10-31",
                max_evaluated_per_league=2000, source_sha256=None):
    if (not isinstance(rows, list) or not rows
            or type(max_evaluated_per_league) is not int
            or not 30 <= max_evaluated_per_league <= 2000):
        raise ValueError("invalid_full_historical_archive_or_limit")
    reports = {}
    for league in LEAGUES:
        reports[league] = evaluate_archive(
            rows, league=league,
            history_start=history_start, evaluation_start=evaluation_start,
            evaluation_end=evaluation_end,
            max_evaluated=max_evaluated_per_league,
            variants=CANDIDATES,
            grade_asian_handicap_proper_scores=True)
    summary = summarize_leagues(reports, source_sha256=source_sha256)
    summary.update(history_start=history_start,
                   evaluation_start=evaluation_start,
                   evaluation_end=evaluation_end,
                   evaluation_sample_cap_per_league=max_evaluated_per_league)
    return summary


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path,
                   default=Path("data/matches/understat_xg_2018_2026.jsonl"))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--history-start", default="2022-08-01")
    p.add_argument("--evaluation-start", default="2024-08-01")
    p.add_argument("--evaluation-end", default="2026-10-31")
    p.add_argument("--max-evaluated-per-league", type=int, default=2000)
    args = p.parse_args(argv)
    if args.output.exists():
        print("REFUSING_TO_OVERWRITE_FULL_ARCHIVE_REPLAY", file=sys.stderr)
        return 2
    try:
        source = args.input.read_bytes()
        if len(source) > 150_000_000:
            raise ValueError("archive_exceeds_bounded_input_limit")
        rows = [json.loads(line) for line in source.splitlines() if line.strip()]
        result = run_archive(
            rows, history_start=args.history_start,
            evaluation_start=args.evaluation_start,
            evaluation_end=args.evaluation_end,
            max_evaluated_per_league=args.max_evaluated_per_league,
            source_sha256=hashlib.sha256(source).hexdigest())
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(result, out, ensure_ascii=False, indent=2, allow_nan=False)
            out.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("UNAUTHENTICATED_RESEARCH_REPLAY_BLOCKED:" + str(exc)[:350],
              file=sys.stderr)
        return 2
    print(json.dumps({
        "status": result["status"],
        "total_matched_historical_fixtures":
            result["total_matched_historical_fixtures"],
        "paired_candidate_minus_baseline":
            result["paired_candidate_minus_baseline"],
        "production_ready": False,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
