"""M100 P1.1: two fixed historical seasons, five-league component replication.

No hyperparameter selection. No bookmaker prices, lineups or live engine edits.
Retrospectively captured Understat xG is NOT a verified as-of source.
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

from scripts.m100_archive_challenger_benchmark import evaluate_archive
from m100_paired_block_uncertainty import METRICS, paired_day_block_intervals
from scripts.m100_component_ablation import (
    DIRECTION_FIELDS, LEAGUES, PAIRS, SCORE_FIELDS, VARIANTS, summarize,
)

PERIODS = {
    "earlier": ("2022-08-01", "2024-08-01", "2025-07-31"),
    "later": ("2022-08-01", "2025-08-01", "2026-07-31"),
}
STATUS = "TWO_INSPECTED_SEASONS_COMPONENT_REPLICATION_NOT_PRODUCTION_VALIDATION"


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _paired_score_uncertainty(reports, *, replicates=600):
    """Require full, hash-matched 1X2 + eight-score case rows in every league."""
    presence = [
        "research_case_full_market_scores" in reports[period][league]
        for period in PERIODS for league in LEAGUES
    ]
    if not any(presence):
        return None
    if not all(presence):
        raise ValueError("partial_case_score_export_across_periods_or_leagues")
    diagnostics = {}
    for period in PERIODS:
        diagnostics[period] = {}
        for league in LEAGUES:
            source = reports[period][league]
            cases = source["research_case_full_market_scores"]
            if (not isinstance(cases, list)
                    or len(cases) != source["actual_compared_fixtures"]
                    or not all(isinstance(c, dict) and
                               set(c.get("per_variant", {})) == set(VARIANTS)
                               for c in cases)):
                raise ValueError("case_score_export_incomplete_or_count_mismatch")
            fingerprint = hashlib.sha256(json.dumps(
                [(c["date"], c["match_id"]) for c in cases],
                separators=(",", ":"), ensure_ascii=False
            ).encode("utf-8")).hexdigest()
            if fingerprint != source["evaluated_fixture_id_sha256"]:
                raise ValueError("case_score_export_fixture_hash_mismatch")
            # The raw case scores MUST reproduce all existing aggregate
            # scores; independently editing one arm cannot forge its CI.
            for variant in VARIANTS:
                for field in METRICS:
                    summary = (source["comparisons"][variant]
                               if field in DIRECTION_FIELDS else
                               source["scoreline_totals_btts_comparisons"][variant])
                    actual = math.fsum(
                        row["per_variant"][variant][field] for row in cases
                    ) / len(cases)
                    if (not math.isfinite(actual)
                            or abs(actual - summary[field]) > 0.0000015):
                        raise ValueError("case_scores_disagree_with_saved_aggregate")
            diagnostics[period][league] = {
                reference + "__to__" + candidate: paired_day_block_intervals(
                    cases, reference=reference, candidate=candidate,
                    replicates=replicates
                ) for reference, candidate in PAIRS
            }
    return diagnostics


def summarize_two_periods(reports):
    """Check EXACT periods and all five leagues; compare fixed components only."""
    if type(reports) is not dict or set(reports) != set(PERIODS):
        raise ValueError("both_predeclared_seasons_required")
    summaries = {}
    for period, expected in PERIODS.items():
        subset = reports[period]
        if type(subset) is not dict or set(subset) != set(LEAGUES):
            raise ValueError("complete_five_league_period_required")
        period_summary = summarize(subset)
        if tuple(period_summary["evaluation_period"]) != expected:
            raise ValueError("period_does_not_match_predeclared_window")
        summaries[period] = period_summary
    if not PERIODS["earlier"][2] < PERIODS["later"][1]:
        raise ValueError("season_windows_overlap")
    for league in LEAGUES:
        if (reports["earlier"][league]["evaluated_fixture_id_sha256"] ==
                reports["later"][league]["evaluated_fixture_id_sha256"]):
            raise ValueError("same_fixture_set_reused_across_periods")

    case_uncertainty = _paired_score_uncertainty(reports)
    contrasts = {}
    for reference, candidate in PAIRS:
        pair = reference + "__to__" + candidate
        by_period = {}
        for period in PERIODS:
            src = summaries[period]["paired_incremental_contrasts"][pair]
            markets = src["multimarket_delta_candidate_minus_reference"]
            direction = src["direction_delta_candidate_minus_reference"]
            if (set(markets) != set(SCORE_FIELDS)
                    or set(direction) != set(DIRECTION_FIELDS)
                    or any(not _finite(x) for x in (*markets.values(), *direction.values()))):
                raise ValueError("missing_paired_score_metrics")
            per_league = summaries[period]["per_league_paired_markets"]
            harm = {
                league: [field for field, delta in
                         per_league[league][pair]["candidate_minus_reference"].items()
                         if delta > 0]
                for league in LEAGUES
            }
            league_direction_loss_delta = {
                league: round(
                    reports[period][league]["comparisons"][candidate]["log_loss"]
                    - reports[period][league]["comparisons"][reference]["log_loss"], 8)
                for league in LEAGUES
            }
            by_period[period] = {
                "direction_delta": direction,
                "eight_market_delta": markets,
                "leagues_with_market_regressions": {
                    league: scores for league, scores in harm.items() if scores
                },
                "league_1x2_log_loss_delta": league_direction_loss_delta,
                "leagues_with_1x2_log_loss_regressions": {
                    league: value for league, value in league_direction_loss_delta.items()
                    if value > 0
                },
                "research_nonworsening_all_eight": (
                    src["research_nonworsening_all_eight"]),
                "research_no_1x2_or_market_regressions": (
                    src["research_nonworsening_all_eight"]
                    and all(value <= 0 for value in league_direction_loss_delta.values())),
            }
        directional_change = {
            field: ("improves_both" if all(by_period[p]["eight_market_delta"][field] < 0
                                           for p in PERIODS)
                    else "worsens_either" if any(by_period[p]["eight_market_delta"][field] > 0
                                                  for p in PERIODS)
                    else "mixed_or_flat")
            for field in SCORE_FIELDS
        }
        contrasts[pair] = {
            "reference": reference, "candidate": candidate,
            "seasons": by_period,
            "market_replication_pattern": directional_change,
            "no_regressed_market_or_league_in_either_season": all(
                by_period[period]["research_no_1x2_or_market_regressions"]
                for period in PERIODS),
            "candidate_parameters_promoted": False,
            "causal_component_effect_proven": False,
        }
    return {
        "status": STATUS,
        "fixed_periods": {k: list(v) for k, v in PERIODS.items()},
        "earlier": summaries["earlier"],
        "later": summaries["later"],
        "total_compared_fixtures_across_periods": sum(
            s["matches"] for s in summaries.values()),
        "paired_incremental_replication": contrasts,
        "all_five_leagues_in_both_periods": True,
        "same_fixture_identities_within_each_period": True,
        "periods_are_disjoint_by_calendar": True,
        "historic_features_use_prior_calendar_days_not_authentic_asof_receipts": True,
        "original_publication_clock_authenticated": False,
        "retrospective_seasons_already_inspected": True,
        "genuinely_untouched_forward_holdout": False,
        "paired_uncertainty_intervals_computed": case_uncertainty is not None,
        "per_league_paired_day_block_uncertainty": case_uncertainty,
        "model_parameters_changed": False,
        "model_promoted": False,
        "lineups_used": False,
        "market_quotes_used": False,
        "production_ready": False,
    }


def replicate_archive(rows, *, estimate_paired_uncertainty=False):
    if type(estimate_paired_uncertainty) is not bool:
        raise ValueError("invalid_uncertainty_request_flag")
    if not isinstance(rows, list) or not rows:
        raise ValueError("nonempty_original_archive_required")
    reports = {
        period: {
            league: evaluate_archive(
                rows, league=league, history_start=start,
                evaluation_start=window_start, evaluation_end=window_end,
                max_evaluated=2000, variants=VARIANTS,
                grade_asian_handicap_proper_scores=True,
                capture_case_full_market_scores=estimate_paired_uncertainty)
            for league in LEAGUES
        }
        for period, (start, window_start, window_end) in PERIODS.items()
    }
    return summarize_two_periods(reports)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(
        "data/matches/understat_xg_2018_2026.jsonl"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--with-paired-uncertainty", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError("refuse_to_overwrite_previous_research_report")
        raw = args.input.read_bytes()
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        result = replicate_archive(
            rows, estimate_paired_uncertainty=args.with_paired_uncertainty)
        result["input_archive_sha256"] = hashlib.sha256(raw).hexdigest()
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        print(json.dumps({
            "status": result["status"],
            "earlier_matches": result["earlier"]["matches"],
            "later_matches": result["later"]["matches"],
            "production_ready": False,
        }))
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("TWO_SEASON_REPLICATION_BLOCKED:" + str(exc)[:300], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
