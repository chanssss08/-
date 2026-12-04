"""Fixed five-league component ablation with matched fixture/multimarket guards.

Research only. This does NOT fit features, promote weights, authenticate
historical source availability, or choose a variant for live predictions.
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

from scripts.m100_archive_challenger_benchmark import evaluate_archive
from scripts.m100_model_bias_audit import LEAGUES
from m100_multimarket_score_audit import (
    PROPER_SCORE_FIELDS, OPTIONAL_ASIAN_PROPER_FIELDS,
    compare_multimarket_scorecards,
)

VARIANTS = ("baseline", "time_decay", "pooled",
            "time_decay_pooled", "time_decay_opponent_pooled")
PAIRS = (
    ("baseline", "time_decay"),
    ("baseline", "pooled"),
    ("pooled", "time_decay_pooled"),
    ("time_decay", "time_decay_pooled"),
    ("time_decay_pooled", "time_decay_opponent_pooled"),
)
SCORE_FIELDS = PROPER_SCORE_FIELDS + OPTIONAL_ASIAN_PROPER_FIELDS
DIRECTION_FIELDS = ("log_loss", "multiclass_brier", "single_choice_accuracy")
STATUS = "FIXED_ALL_FIVE_COMPONENT_ABLATION_RESEARCH_ONLY"


def _valid_metric(value):
    return type(value) in (int, float) and math.isfinite(value)


def _sha(value):
    return (type(value) is str and len(value) == 64
            and all(x in "0123456789abcdef" for x in value))


def summarize(reports):
    """Only complete, untruncated, identical-date five-league paired reports."""
    if type(reports) is not dict or set(reports) != set(LEAGUES):
        raise ValueError("all_five_leagues_required")
    counts = {}
    periods = set()
    per_league = {}
    for league in LEAGUES:
        report = reports[league]
        if type(report) is not dict:
            raise ValueError("invalid_league_report")
        n = report.get("actual_compared_fixtures")
        cap = report.get("evaluation_sample_cap")
        digest = report.get("evaluated_fixture_id_sha256")
        interval = tuple(report.get(k) for k in (
            "historical_start", "evaluation_start", "evaluation_end"))
        try:
            parsed_dates = [date.fromisoformat(value) for value in interval]
            if (any(parsed_dates[i].isoformat() != interval[i] for i in range(3))
                    or not parsed_dates[0] < parsed_dates[1] <= parsed_dates[2]):
                raise ValueError("invalid_chronological_component_period")
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid_chronological_component_period") from exc
        periods.add(interval)
        if (report.get("status") != "DATE_ORDERED_ARCHIVE_CHALLENGER_DIAGNOSTIC_NOT_FORWARD_VALIDATION"
                or report.get("league") != league
                or type(n) is not int or n < 60
                or type(cap) is not int or not n < cap
                or not _sha(digest)
                or not all(type(v) is str and len(v) == 10 for v in interval)
                or report.get("selected_candidates_predeclared") != list(VARIANTS)
                or report.get("same_fixtures_all_candidates") is not True
                or report.get("same_day_matches_excluded_from_features") is not True
                or report.get("market_free_asian_handicap_proper_score_metrics_computed") is not True
                or report.get("historical_prematch_source_availability_authenticated") is not False
                or report.get("untouched_holdout_verified") is not False
                or report.get("model_weights_auto_updated") is not False
                or report.get("production_ready") is not False):
            raise ValueError("invalid_capped_or_promoted_component_cohort")
        direction = report.get("comparisons")
        scores = report.get("scoreline_totals_btts_comparisons")
        if type(direction) is not dict or type(scores) is not dict or (
                set(direction) != set(VARIANTS) or set(scores) != set(VARIANTS)):
            raise ValueError("fixed_variant_set_required")
        for name, cards, fields in (("1x2", direction, DIRECTION_FIELDS),
                                     ("multimarket", scores, SCORE_FIELDS)):
            for variant in VARIANTS:
                card = cards[variant]
                if (type(card) is not dict or card.get("matches") != n
                        or (name == "multimarket" and card.get("fixture_identity_sha256") != digest)
                        or any(not _valid_metric(card.get(field)) for field in fields)):
                    raise ValueError("unpaired_or_incomplete_" + name + "_scores")
        compared = {}
        for reference, candidate in PAIRS:
            key = reference + "__to__" + candidate
            compared[key] = compare_multimarket_scorecards(
                {reference: scores[reference], candidate: scores[candidate]},
                reference)[candidate]
        counts[league] = n
        per_league[league] = compared
    if len(periods) != 1:
        raise ValueError("different_evaluation_periods")
    total = sum(counts.values())

    def weighted(group, fields):
        return {
            variant: {
                field: round(math.fsum(reports[lg][group][variant][field] * counts[lg]
                                       for lg in LEAGUES) / total, 8)
                for field in fields}
            for variant in VARIANTS}

    directions = weighted("comparisons", DIRECTION_FIELDS)
    scores = weighted("scoreline_totals_btts_comparisons", SCORE_FIELDS)
    pairs = {}
    for reference, candidate in PAIRS:
        key = reference + "__to__" + candidate
        delta = {field: round(scores[candidate][field] - scores[reference][field], 8)
                 for field in SCORE_FIELDS}
        ll_delta = round(directions[candidate]["log_loss"] -
                         directions[reference]["log_loss"], 8)
        pairs[key] = {
            "reference": reference, "candidate": candidate,
            "direction_delta_candidate_minus_reference": {
                field: round(directions[candidate][field] -
                             directions[reference][field], 8)
                for field in DIRECTION_FIELDS},
            "multimarket_delta_candidate_minus_reference": delta,
            "worsened_proper_scores": [field for field, value in delta.items() if value > 0],
            "improved_proper_scores": [field for field, value in delta.items() if value < 0],
            "research_nonworsening_all_eight": (
                ll_delta <= 0 and all(value <= 0 for value in delta.values())
                and all(all(value <= 0 for value in per_league[lg][key]["candidate_minus_reference"].values())
                        for lg in LEAGUES)),
            "causal_component_effect_proven": False,
            "production_promotion_authorized": False,
        }
    return {
        "status": STATUS, "evaluation_period": list(next(iter(periods))),
        "matches": total, "league_counts": counts,
        "fixed_variants": list(VARIANTS),
        "weighted_1x2": directions,
        "weighted_full_matrix": scores,
        "paired_incremental_contrasts": pairs,
        "per_league_paired_markets": per_league,
        "same_fixture_identity_checked_within_each_league": True,
        "all_five_leagues_required": True, "full_evaluation_not_truncated": True,
        "unverified_asof_source_timestamps": True,
        "retrospective_inspected_cohort": True,
        "paired_uncertainty_intervals_computed": False,
        "lineup_feature_used": False, "live_market_prices_used": False,
        "model_parameters_changed": False, "model_promoted": False,
        "production_ready": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=Path("data/matches/understat_xg_2018_2026.jsonl"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--history-start", default="2022-08-01")
    parser.add_argument("--evaluation-start", default="2025-08-01")
    parser.add_argument("--evaluation-end", default="2026-07-31")
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError("refusing_to_overwrite_existing_report")
        raw = args.input.read_bytes()
        archive = [json.loads(line) for line in raw.splitlines() if line.strip()]
        reports = {
            league: evaluate_archive(
                archive, league=league, history_start=args.history_start,
                evaluation_start=args.evaluation_start,
                evaluation_end=args.evaluation_end,
                max_evaluated=2000, variants=VARIANTS,
                grade_asian_handicap_proper_scores=True)
            for league in LEAGUES}
        result = summarize(reports)
        result["archive_sha256"] = hashlib.sha256(raw).hexdigest()
        result["archive_source_time_authenticated"] = False
        with args.output.open("x", encoding="utf-8") as destination:
            json.dump(result, destination, ensure_ascii=False, indent=2, allow_nan=False)
            destination.write("\n")
        print(json.dumps({"status": result["status"], "matches": result["matches"],
                          "production_ready": False}, ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("COMPONENT_ABLATION_BLOCKED:" + str(exc)[:300], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
