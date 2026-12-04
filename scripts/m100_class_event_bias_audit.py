"""P1.7: original-byte-gated, inspected-season class/event calibration diagnostics.

Research only. Historical calendar order does not establish original data as-of,
a new holdout, bookmaker superiority, or permission to change live model weights.
"""
from __future__ import annotations

from collections import Counter
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_xg_source_integrity_gate import verify_local_xg
from scripts.m100_archive_challenger_benchmark import evaluate_archive
from scripts.m100_component_temporal_replication import PERIODS
from scripts.m100_component_ablation import LEAGUES

OUTCOMES = ("H", "D", "A")
EVENTS = ("over_2_5", "over_3_5", "btts_yes", "total_0_1", "total_2_3", "total_4_plus")
STATUS = "TWO_SEASON_FIVE_LEAGUE_BIAS_DIAGNOSTIC_RESEARCH_ONLY"


def _valid_probability(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1


def _assert_simplex(probabilities, keys):
    if (not isinstance(probabilities, dict) or set(probabilities) != set(keys)
            or any(not _valid_probability(probabilities[k]) for k in keys)
            or not math.isclose(math.fsum(probabilities.values()), 1.0,
                                rel_tol=0, abs_tol=1e-6)):
        raise ValueError("invalid_normalized_probability_distribution")


def score_cases(cases, *, minimum=60):
    """Compute honest fixture-weighted calibration with no outcome filtering."""
    if (type(minimum) is not int or minimum < 1 or not isinstance(cases, list)
            or len(cases) < minimum):
        raise ValueError("insufficient_full_case_cohort")
    seen = set()
    probabilities = {name: [] for name in OUTCOMES + EVENTS}
    observed = {name: [] for name in OUTCOMES + EVENTS}
    top = Counter()
    ll, brier, hits = [], [], []
    for record in cases:
        if not isinstance(record, dict):
            raise ValueError("invalid_case_record")
        mid, day, actual = (record.get("match_id"), record.get("date"),
                            record.get("actual"))
        if (not isinstance(mid, str) or not mid.startswith("understat:")
                or mid in seen or type(day) is not str or actual not in OUTCOMES):
            raise ValueError("duplicate_or_invalid_case_identity")
        try:
            parsed = date.fromisoformat(day)
        except ValueError as exc:
            raise ValueError("invalid_case_date") from exc
        if parsed.isoformat() != day:
            raise ValueError("invalid_case_date")
        seen.add(mid)
        forecast = record.get("forecast_probabilities_by_candidate")
        events = record.get("goal_event_probabilities_by_candidate")
        actual_events = record.get("actual_binary_events")
        if (not isinstance(forecast, dict) or set(forecast) != {"baseline"}
                or not isinstance(events, dict) or set(events) != {"baseline"}
                or not isinstance(actual_events, dict) or set(actual_events) != set(EVENTS)
                or any(type(actual_events[key]) is not bool for key in EVENTS)):
            raise ValueError("missing_or_extra_original_baseline_event_fields")
        f, e = forecast["baseline"], events["baseline"]
        _assert_simplex(f, OUTCOMES)
        _assert_simplex({key: e[key] for key in ("total_0_1", "total_2_3", "total_4_plus")}
                        if isinstance(e, dict) and set(e) == set(EVENTS) else None,
                        ("total_0_1", "total_2_3", "total_4_plus"))
        if (any(not _valid_probability(e[key]) for key in EVENTS)
                or e["over_3_5"] > e["over_2_5"] + 1e-7
                or abs(e["over_3_5"] - e["total_4_plus"]) > 1e-7
                or e["over_2_5"] + 1e-7 < e["total_4_plus"]):
            raise ValueError("incoherent_goals_event_probabilities")
        actual_bucket = sum(actual_events[k] for k in ("total_0_1", "total_2_3", "total_4_plus"))
        if (actual_bucket != 1
                or actual_events["over_3_5"] != actual_events["total_4_plus"]
                or (actual_events["over_3_5"] and not actual_events["over_2_5"])
                or (actual_events["over_2_5"] and actual_events["total_0_1"])):
            raise ValueError("incoherent_goals_actual_events")
        top_class = max(OUTCOMES, key=lambda key: f[key])
        top[top_class] += 1
        hits.append(int(top_class == actual))
        ll.append(-math.log(max(f[actual], 1e-15)))
        brier.append(math.fsum((f[k] - (k == actual))**2 for k in OUTCOMES))
        for k in OUTCOMES:
            probabilities[k].append(f[k]); observed[k].append(int(k == actual))
        for k in EVENTS:
            probabilities[k].append(e[k]); observed[k].append(int(actual_events[k]))
    count = len(cases)
    diagnostics = {}
    for k in OUTCOMES + EVENTS:
        mean_p = math.fsum(probabilities[k]) / count
        rate = math.fsum(observed[k]) / count
        diagnostics[k] = {
            "predicted_rate": round(mean_p, 8),
            "observed_rate": round(rate, 8),
            "observed_minus_predicted": round(rate - mean_p, 8),
            "binary_brier": round(math.fsum((p-y)**2 for p, y in zip(
                probabilities[k], observed[k])) / count, 8),
        }
    return {
        "fixtures": count,
        "fixture_ids_sha256": hashlib.sha256(json.dumps(
            [(c["date"], c["match_id"]) for c in cases],
            separators=(",", ":"), ensure_ascii=False).encode()).hexdigest(),
        "mean_1x2_log_loss": round(math.fsum(ll) / count, 8),
        "mean_multiclass_brier": round(math.fsum(brier) / count, 8),
        "top_choice_accuracy": round(math.fsum(hits) / count, 8),
        "top_choice_distribution": {k: top[k] for k in OUTCOMES},
        "class_and_goal_event_calibration": diagnostics,
        "no_outcome_dependent_match_exclusion": True,
    }


def replay_inspected_seasons(rows, *, evaluator=evaluate_archive):
    """Predeclared two disjoint seasons and all five leagues, no cherry-picking."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("nonempty_archive_required")
    # Rejoin full-time outcomes to original archived fixture IDs: malformed or
    # relabelled score exports cannot invent an easier actual or goal outcome.
    by_id = {}
    for row in rows:
        if not isinstance(row, dict) or type(row.get("source_match_id")) is not str:
            raise ValueError("invalid_original_archive_fixture_identity")
        mid = "understat:" + row["source_match_id"]
        if mid in by_id:
            raise ValueError("duplicate_original_archive_fixture_id")
        by_id[mid] = row
    by_period, identities = {}, set()
    for period, (history_start, evaluation_start, evaluation_end) in PERIODS.items():
        by_period[period] = {}
        for league in LEAGUES:
            report = evaluator(rows, league=league, history_start=history_start,
                               evaluation_start=evaluation_start,
                               evaluation_end=evaluation_end,
                               max_evaluated=2000, variants=("baseline",),
                               capture_case_probabilities=True,
                               grade_asian_handicap_proper_scores=True)
            if (not isinstance(report, dict)
                    or report.get("status") != "DATE_ORDERED_ARCHIVE_CHALLENGER_DIAGNOSTIC_NOT_FORWARD_VALIDATION"
                    or report.get("league") != league
                    or tuple(report.get(k) for k in ("historical_start", "evaluation_start", "evaluation_end")) !=
                        (history_start, evaluation_start, evaluation_end)
                    or report.get("selected_candidates_predeclared") != ["baseline"]
                    or report.get("same_fixtures_all_candidates") is not True
                    or report.get("same_day_matches_excluded_from_features") is not True
                    or report.get("historical_prematch_source_availability_authenticated") is not False
                    or report.get("untouched_holdout_verified") is not False
                    or report.get("production_ready") is not False
                    or report.get("market_free_asian_handicap_proper_score_metrics_computed") is not True):
                raise ValueError("retrospective_cohort_contract_invalid")
            cases = report.get("research_case_probabilities")
            n = report.get("actual_compared_fixtures")
            cap = report.get("evaluation_sample_cap")
            if (type(n) is not int or n < 60 or type(cap) is not int or not n < cap
                    or not isinstance(cases, list) or len(cases) != n):
                raise ValueError("truncated_or_incomplete_case_export")
            # Account for EVERY archived completed fixture in the declared
            # period, including those lacking enough strictly prior history.
            full_window = sum(row.get("league") == league and
                              type(row.get("date")) is str and
                              evaluation_start <= row["date"] <= evaluation_end
                              for row in rows)
            excluded = report.get("excluded")
            if (not isinstance(excluded, dict)
                    or any(type(v) is not int or v < 0 for v in excluded.values())
                    or n + sum(excluded.values()) != full_window):
                raise ValueError("evaluation_census_not_reconciled")
            result = score_cases(cases)
            result["original_fulltime_matches_in_window"] = full_window
            result["unscored_due_to_missing_prior_history_or_blocked_estimation"] = sum(excluded.values())
            result["unscored_reasons"] = dict(excluded)
            result["evaluated_coverage_of_original_window"] = round(n / full_window, 8)
            if result["fixture_ids_sha256"] != report.get("evaluated_fixture_id_sha256"):
                raise ValueError("fixture_hash_disagrees_with_benchmark")
            baseline = report.get("comparisons", {}).get("baseline", {})
            for output_field, report_field in (
                    ("mean_1x2_log_loss", "log_loss"),
                    ("mean_multiclass_brier", "multiclass_brier"),
                    ("top_choice_accuracy", "single_choice_accuracy")):
                expected = baseline.get(report_field)
                if (type(expected) not in (int, float) or not math.isfinite(expected)
                        or abs(result[output_field] - expected) > 0.0000015):
                    raise ValueError("case_metrics_do_not_rebuild_benchmark")
            for case in cases:
                unique = case["match_id"]
                if unique in identities:
                    raise ValueError("fixture_reused_across_leagues_or_seasons")
                identities.add(unique)
                original = by_id.get(unique)
                if not isinstance(original, dict):
                    raise ValueError("evaluated_fixture_missing_from_original_archive")
                home, away = original.get("home_goals"), original.get("away_goals")
                if (type(home) is not int or type(away) is not int
                        or home < 0 or away < 0):
                    raise ValueError("invalid_original_full_time_score")
                correct = "H" if home > away else "D" if home == away else "A"
                total = home + away
                derived = {"over_2_5": total > 2, "over_3_5": total > 3,
                           "btts_yes": home > 0 and away > 0,
                           "total_0_1": total <= 1,
                           "total_2_3": 2 <= total <= 3,
                           "total_4_plus": total >= 4}
                if (original.get("league") != league
                        or original.get("date") != case["date"]
                        or not evaluation_start <= case["date"] <= evaluation_end
                        or case["actual"] != correct
                        or case["actual_binary_events"] != derived):
                    raise ValueError("evaluated_case_disagrees_with_original_full_time_score")
            by_period[period][league] = result
    return {
        "status": STATUS,
        "periods": {k: list(v) for k, v in PERIODS.items()},
        "per_league_period": by_period,
        "total_unique_fixtures": len(identities),
        "all_five_leagues_and_two_seasons_required": True,
        "already_inspected_retrospective_cases": True,
        "publisher_source_asof_verified": False,
        "independent_future_holdout_verified": False,
        "model_parameters_modified": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def run_bound_replay(data_root, *, verification=verify_local_xg,
                     evaluator=evaluate_archive):
    """Verify entire local source archive BEFORE reading retrospective cases."""
    root = Path(data_root).resolve()
    audit = verification(root)
    if (not isinstance(audit, dict)
            or audit.get("status") != "LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY"
            or audit.get("production_ready") is not False
            or audit.get("source_identity_authenticated") is not False
            or audit.get("historical_prematch_availability_verified") is not False):
        raise ValueError("full_original_xg_source_byte_verification_required")
    source = (root / "understat_xg_2018_2026.jsonl").read_bytes()
    if hashlib.sha256(source).hexdigest() != audit.get("original_dataset_sha256"):
        raise ValueError("xg_archive_changed_after_original_byte_verification")
    rows = [json.loads(line) for line in source.splitlines() if line.strip()]
    result = replay_inspected_seasons(rows, evaluator=evaluator)
    result["xg_source_byte_audit"] = audit
    result["xg_archive_sha256"] = audit["original_dataset_sha256"]
    result["source_integrity_gate_required_and_passed_locally"] = True
    return result


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("BIAS_AUDIT_REPORT_EXISTS", file=sys.stderr)
        return 2
    try:
        report = run_bound_replay(args.data_root)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as dest:
            json.dump(report, dest, ensure_ascii=False, indent=2, allow_nan=False)
            dest.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("P17_BIAS_AUDIT_BLOCKED:" + str(exc)[:300], file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"],
                      "fixtures": report["total_unique_fixtures"],
                      "production_ready": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
