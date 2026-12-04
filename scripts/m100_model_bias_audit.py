"""Retrospective whole-archive M100 choice and goal-range bias audit.

Scores ALL eligible matched calendar-prior fixtures, not a fixed count or a
hand-picked list. No booked odds, source-clock certification, automatic weight
updates or CI dependency. Diagnostics alone never validate future win rates.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_archive_challenger_benchmark import (
    SUPPORTED_VARIANTS, evaluate_archive,
)

SIDES = ("H", "D", "A")
EVENTS = ("over_2_5", "over_3_5", "btts_yes",
          "total_0_1", "total_2_3", "total_4_plus")
GOAL_BUCKETS = ("total_0_1", "total_2_3", "total_4_plus")
BINS = (0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
LEAGUES = (
    "england_premier_league", "france_ligue_1", "germany_bundesliga",
    "italy_serie_a", "spain_la_liga",
)


def _valid_probability(value):
    return (type(value) in (float, int) and math.isfinite(value)
            and 0 <= value <= 1)


def _fraction(numerator, denominator):
    return round(numerator / denominator, 8) if denominator else None


def _validate_case(case, candidates):
    if not isinstance(case, dict):
        raise ValueError("invalid_paired_case")
    mid, league, day = (case.get("match_id"), case.get("league"),
                        case.get("date"))
    if not isinstance(mid, str) or not mid.startswith("understat:"):
        raise ValueError("invalid_understat_fixture_identity")
    if league not in LEAGUES:
        raise ValueError("unknown_competition_in_bias_audit")
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("invalid_fixture_calendar_date")
    if case.get("actual") not in SIDES:
        raise ValueError("missing_actual_90min_result")
    predictions = case.get("forecast_probabilities_by_candidate")
    markets = case.get("goal_event_probabilities_by_candidate")
    observed = case.get("actual_binary_events")
    if (not isinstance(predictions, dict)
            or not isinstance(markets, dict)
            or set(predictions) != set(candidates)
            or set(markets) != set(candidates)
            or not isinstance(observed, dict) or set(observed) != set(EVENTS)
            or any(type(observed[e]) is not bool for e in EVENTS)):
        raise ValueError("not_the_exact_same_fixture_and_candidate_event_set")
    if (sum(observed[k] for k in GOAL_BUCKETS) != 1
            or observed["over_3_5"] != observed["total_4_plus"]
            or observed["over_2_5"] < observed["over_3_5"]):
        raise ValueError("actual_goal_bucket_labels_disagree")
    for name in candidates:
        p, events = predictions[name], markets[name]
        if (not isinstance(p, dict) or set(p) != set(SIDES)
                or any(not _valid_probability(p[k]) for k in SIDES)
                or abs(math.fsum(p.values()) - 1) > 2e-5):
            raise ValueError("invalid_original_research_three_way_mass")
        if (not isinstance(events, dict) or set(events) != set(EVENTS)
                or any(not _valid_probability(events[k]) for k in EVENTS)
                or abs(math.fsum(events[k] for k in GOAL_BUCKETS) - 1) > 1e-8
                or abs(events["over_3_5"] - events["total_4_plus"]) > 1e-8
                or events["over_2_5"] + 1e-9 < events["over_3_5"]):
            raise ValueError("invalid_model_total_goal_event_mass")


def _candidate_metrics(cases, name):
    n = len(cases)
    selected, actual = Counter(), Counter()
    confusion = {s: Counter() for s in SIDES}
    scores, logloss, brier = [], [], []
    events = {e: {"forecast": 0.0, "actual": 0, "brier": 0.0,
                   "chosen_over_half": 0} for e in EVENTS}
    p_sum = {s: 0.0 for s in SIDES}
    bins = [{"n": 0, "confidence": 0.0, "correct": 0} for _ in range(len(BINS)-1)]
    goal_bucket_selected = Counter()
    for row in cases:
        p = row["forecast_probabilities_by_candidate"][name]
        actual_side = row["actual"]
        top = max(SIDES, key=lambda side: p[side])
        selected[top] += 1
        actual[actual_side] += 1
        confusion[actual_side][top] += 1
        hit = top == actual_side
        scores.append(int(hit))
        logloss.append(-math.log(max(p[actual_side], 1e-15)))
        brier.append(math.fsum((p[s] - (s == actual_side)) ** 2 for s in SIDES))
        for side in SIDES:
            p_sum[side] += p[side]
        top_p = p[top]
        index = next(i for i in range(len(BINS)-1)
                     if BINS[i] <= top_p <= BINS[i+1]
                     and (i == len(BINS)-2 or top_p < BINS[i+1]))
        bins[index]["n"] += 1
        bins[index]["confidence"] += top_p
        bins[index]["correct"] += int(hit)
        q = row["goal_event_probabilities_by_candidate"][name]
        truth = row["actual_binary_events"]
        goal_bucket_selected[max(GOAL_BUCKETS, key=lambda k: q[k])] += 1
        for event in EVENTS:
            e = events[event]
            e["forecast"] += q[event]
            e["actual"] += int(truth[event])
            e["brier"] += (q[event] - int(truth[event])) ** 2
            e["chosen_over_half"] += q[event] > 0.5
    by_side = {}
    for s in SIDES:
        forecast_share = p_sum[s] / n
        empirical_share = actual[s] / n
        chosen_share = selected[s] / n
        by_side[s] = {
            "actual_count": actual[s],
            "top_choice_count": selected[s],
            "actual_share": round(empirical_share, 8),
            "top_choice_share": round(chosen_share, 8),
            "mean_model_probability": round(forecast_share, 8),
            "mean_probability_minus_actual_share": round(forecast_share-empirical_share, 8),
            "top_choice_share_minus_actual_share": round(chosen_share-empirical_share, 8),
            "correct_when_predicted": _fraction(confusion[s][s], selected[s]),
            "recall_when_actual": _fraction(confusion[s][s], actual[s]),
        }
    reliability = []
    for i, b in enumerate(bins):
        reliability.append({
            "confidence_interval": [BINS[i], BINS[i+1]],
            "cases": b["n"],
            "mean_top_confidence": _fraction(b["confidence"], b["n"]),
            "top_choice_accuracy_in_bin": _fraction(b["correct"], b["n"]),
            "small_sample_calibration_warning": b["n"] < 20,
        })
    ece = math.fsum(b["n"] / n *
                    abs((b["confidence"]/b["n"]) - (b["correct"]/b["n"]))
                    for b in bins if b["n"])
    alert = []
    for s in SIDES:
        if n >= 30 and abs(by_side[s]["top_choice_share_minus_actual_share"]) >= .15:
            alert.append("top_choice_concentration_vs_actual_" + s)
        if n >= 30 and abs(by_side[s]["mean_probability_minus_actual_share"]) >= .10:
            alert.append("mean_class_probability_gap_" + s)
    # A persistent single modal bucket is a genuine output-concentration
    # diagnostic, not a reason to artificially boost 4+ scorelines.
    if n >= 30:
        for bucket in GOAL_BUCKETS:
            model_share = goal_bucket_selected[bucket] / n
            observed_share = math.fsum(int(row["actual_binary_events"][bucket])
                                      for row in cases) / n
            if model_share >= .8 and observed_share <= .6:
                alert.append("modal_goal_bucket_concentration_" + bucket)
    goal_events = {}
    for name_event, e in events.items():
        predicted = e["forecast"] / n
        empirical = e["actual"] / n
        goal_events[name_event] = {
            "mean_model_event_probability": round(predicted, 8),
            "observed_event_share": round(empirical, 8),
            "mean_model_minus_observed": round(predicted-empirical, 8),
            "brier": round(e["brier"]/n, 8),
            "probability_above_half_fraction": round(e["chosen_over_half"]/n, 8),
        }
        if n >= 30 and abs(predicted-empirical) >= .10:
            alert.append("goal_event_probability_gap_" + name_event)
    return {
        "fixtures": n,
        "top_choice_accuracy": round(math.fsum(scores)/n, 8),
        "log_loss": round(math.fsum(logloss)/n, 8),
        "multiclass_brier": round(math.fsum(brier)/n, 8),
        "observed_vs_selected_vs_forecast_1x2": by_side,
        "confusion_by_actual_HDA": {
            side: {pick: confusion[side][pick] for pick in SIDES} for side in SIDES},
        "goal_events": goal_events,
        "model_modal_total_bucket_counts": {
            k: goal_bucket_selected[k] for k in GOAL_BUCKETS},
        "observed_total_bucket_counts": {
            k: sum(int(x["actual_binary_events"][k]) for x in cases)
            for k in GOAL_BUCKETS},
        "top_confidence_reliability": reliability,
        "top_choice_expected_calibration_error_descriptive": round(ece, 8),
        "review_flags_heuristic_not_significance_tests": sorted(alert),
        "minimum_sample_per_reliability_bin_for_review": 20,
        "statistical_significance_or_independent_calibration_proven": False,
    }


def audit_bias(cases, *, candidates=("baseline", "time_decay_opponent_pooled")):
    if (not isinstance(cases, list) or not 1 <= len(cases) <= 10000
            or not isinstance(candidates, (tuple, list))
            or len(candidates) < 1 or len(candidates) > 8
            or candidates[0] != "baseline"
            or len(set(candidates)) != len(candidates)
            or any(name not in SUPPORTED_VARIANTS for name in candidates)):
        raise ValueError("invalid_whole_archive_bias_cohort_or_candidates")
    checked = set()
    for row in cases:
        _validate_case(row, candidates)
        key = (row["league"], row["date"], row["match_id"])
        if key in checked:
            raise ValueError("duplicate_calendar_research_fixture")
        checked.add(key)
    ordered = sorted(cases, key=lambda r: (r["date"], r["league"], r["match_id"]))
    per_candidate = {name: _candidate_metrics(ordered, name) for name in candidates}
    matched_pairs = {}
    first = candidates[0]
    for name in candidates[1:]:
        base, challenger = per_candidate[first], per_candidate[name]
        switches = Counter()
        for case in ordered:
            p = case["forecast_probabilities_by_candidate"]
            old = max(SIDES, key=lambda side: p[first][side])
            new = max(SIDES, key=lambda side: p[name][side])
            if old == new:
                switches["unchanged"] += 1
            elif new == case["actual"]:
                switches["changed_to_correct"] += 1
            elif old == case["actual"]:
                switches["changed_from_correct"] += 1
            else:
                switches["changed_but_both_wrong"] += 1
        matched_pairs[name] = {
            "paired_fixture_count": len(ordered),
            "candidate_minus_baseline_log_loss": round(challenger["log_loss"]-base["log_loss"], 8),
            "candidate_minus_baseline_multiclass_brier": round(challenger["multiclass_brier"]-base["multiclass_brier"], 8),
            "candidate_minus_baseline_top_choice_accuracy": round(challenger["top_choice_accuracy"]-base["top_choice_accuracy"], 8),
            "top_direction_switches": {
                key: switches[key] for key in ("unchanged", "changed_to_correct",
                                               "changed_from_correct", "changed_but_both_wrong")},
            "same_fixture_full_scorecard_required": True,
            "winner_promoted": False,
        }
    league_metrics = {}
    for league in sorted({row["league"] for row in ordered}):
        subset = [row for row in ordered if row["league"] == league]
        league_metrics[league] = {
            name: _candidate_metrics(subset, name) for name in candidates}
    year_metrics = {}
    for year in sorted({row["date"][:4] for row in ordered}):
        subset = [row for row in ordered if row["date"].startswith(year)]
        year_metrics[year] = {
            name: _candidate_metrics(subset, name) for name in candidates}
    return {
        "status": "WHOLE_AVAILABLE_ARCHIVE_MODEL_BIAS_DIAGNOSTIC_NOT_LIVE_VALIDATION",
        "real_calendar_prior_fixtures": len(ordered),
        "fixtures_by_league": dict(sorted(Counter(row["league"] for row in ordered).items())),
        "fixture_membership_sha256": hashlib.sha256(json.dumps([
            (x["date"], x["league"], x["match_id"]) for x in ordered],
            ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest(),
        "selected_model_names": list(candidates),
        "candidate_direction_and_goal_bias": per_candidate,
        "by_league_direction_and_goal_bias": league_metrics,
        "by_calendar_year_direction_and_goal_bias": year_metrics,
        "paired_candidate_minus_baseline": matched_pairs,
        "all_candidates_scored_exact_same_fixture_set": True,
        "market_prices_in_model": False,
        "starting_lineups_used": False,
        "source_publication_clocks_independently_attested": False,
        "untouched_forward_cohort_revalidated": False,
        "model_weights_modified": False,
        "betting_direction_authorized": False,
        "production_ready": False,
        "interpretation": (
            "H/D/A choice concentration, probability gaps, confusion, O/U 2.5/3.5, "
            "BTTS and 0-1/2-3/4+ events are computed from every eligible "
            "calendar-prior archive fixture in the chosen leagues and period. "
            "Class imbalance is evidence to inspect, never permission to "
            "artificially force more away wins, draws or high-goal predictions. "
            "Historical xG was retrospectively collected; no prospective "
            "source-time attestation or model promotion is inferred."),
    }


def evaluate_all(rows, *, leagues=LEAGUES, challenger="time_decay_opponent_pooled",
                 history_start="2022-08-01", evaluation_start="2025-08-01",
                 evaluation_end="2026-07-31", max_evaluated_per_league=2000):
    if (not isinstance(leagues, (tuple, list)) or not leagues
            or len(set(leagues)) != len(leagues)
            or any(league not in LEAGUES for league in leagues)
            or challenger not in SUPPORTED_VARIANTS or challenger == "baseline"
            or type(max_evaluated_per_league) is not int
            or not 30 <= max_evaluated_per_league <= 2000):
        raise ValueError("invalid_whole_archive_selection")
    cases, coverage = [], {}
    for league in leagues:
        benchmark = evaluate_archive(
            rows, league=league, history_start=history_start,
            evaluation_start=evaluation_start, evaluation_end=evaluation_end,
            max_evaluated=max_evaluated_per_league,
            variants=("baseline", challenger), capture_case_probabilities=True)
        league_cases = benchmark.pop("research_case_probabilities")
        if len(league_cases) != benchmark["actual_compared_fixtures"]:
            raise ValueError("source_benchmark_case_count_mismatch")
        for case in league_cases:
            cases.append({"league": league, **case})
        coverage[league] = {
            "calendar_prior_eligible": len(league_cases),
            "exclusions": benchmark["excluded"],
            "fixture_identity_sha256": benchmark["evaluated_fixture_id_sha256"],
            "both_models_same_fixtures": benchmark["same_fixtures_all_candidates"],
        }
    if not cases:
        raise ValueError("no_eligible_retrospective_fixtures_for_requested_period")
    result = audit_bias(cases, candidates=("baseline", challenger))
    result["underlying_same_fixture_benchmark_coverage"] = coverage
    result["requested_leagues"] = list(leagues)
    result["history_start"] = history_start
    result["evaluation_start"] = evaluation_start
    result["evaluation_end"] = evaluation_end
    result["max_evaluated_per_league"] = max_evaluated_per_league
    result["truncation_not_denied"] = any(
        row["calendar_prior_eligible"] == max_evaluated_per_league
        for row in coverage.values())
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path,
                   default=Path("data/matches/understat_xg_2018_2026.jsonl"))
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--league", action="append", choices=LEAGUES)
    p.add_argument("--challenger", default="time_decay_opponent_pooled",
                   choices=tuple(v for v in SUPPORTED_VARIANTS if v != "baseline"))
    p.add_argument("--history-start", default="2022-08-01")
    p.add_argument("--evaluation-start", default="2025-08-01")
    p.add_argument("--evaluation-end", default="2026-07-31")
    p.add_argument("--max-evaluated-per-league", type=int, default=2000)
    args = p.parse_args(argv)
    if args.output.exists():
        print("REFUSING_TO_OVERWRITE_EXISTING_BIAS_AUDIT", file=sys.stderr)
        return 2
    try:
        original = args.input.read_bytes()
        rows = [json.loads(line) for line in original.splitlines() if line.strip()]
        result = evaluate_all(
            rows, leagues=tuple(args.league) if args.league else LEAGUES,
            challenger=args.challenger, history_start=args.history_start,
            evaluation_start=args.evaluation_start,
            evaluation_end=args.evaluation_end,
            max_evaluated_per_league=args.max_evaluated_per_league)
        result["original_xg_archive_file_sha256"] = hashlib.sha256(original).hexdigest()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("MODEL_BIAS_AUDIT_BLOCKED:" + str(exc)[:300], file=sys.stderr)
        return 2
    print(json.dumps({
        "status": result["status"],
        "fixtures": result["real_calendar_prior_fixtures"],
        "leagues": result["fixtures_by_league"],
        "review_flags": {
            name: r["review_flags_heuristic_not_significance_tests"]
            for name, r in result["candidate_direction_and_goal_bias"].items()},
        "production_ready": False,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
