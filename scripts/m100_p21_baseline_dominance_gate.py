"""P2.1 paired GOALS vs xG historical scorecard regression guard.

No forward-authenticated prediction exists in this report. A simple goals-only
baseline beating a research xG model on the stored paired proper scores is a
reason to withhold model-promotional claims, not to fit a new coefficient to an
already-inspected historic cohort.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

SEASONS = ("2022-23", "2023-24", "2024-25", "2025-26")
LEAGUES = (
    "england_premier_league", "france_ligue_1", "germany_bundesliga",
    "italy_serie_a", "spain_la_liga",
)
METHODS = ("goals_only", "historical_xg")
SCORES = ("log_loss", "brier_score")
TOL = 0.000003


def _finite(value, minimum=0.0, maximum=None):
    return (type(value) in (int, float) and math.isfinite(value)
            and value >= minimum
            and (maximum is None or value <= maximum))


def _metrics_pair(item, *, label):
    if not isinstance(item, dict):
        raise ValueError("invalid_paired_scorecard:" + label)
    values = {}
    for method in METHODS:
        group = item.get(method)
        if (not isinstance(group, dict)
                or type(group.get("matches")) is not int
                or group["matches"] <= 0
                or not _finite(group.get("log_loss"))
                or not _finite(group.get("brier_score"), maximum=2)
                or not _finite(group.get("direction_accuracy"), maximum=1)):
            raise ValueError("invalid_method_scorecard:" + label + ":" + method)
        values[method] = group
    n = values["goals_only"]["matches"]
    if values["historical_xg"]["matches"] != n:
        raise ValueError("unpaired_model_fixture_denominator:" + label)
    delta = item.get("delta_goals_minus_xg")
    if delta is not None:
        if not isinstance(delta, dict):
            raise ValueError("invalid_delta_object:" + label)
        for k in SCORES:
            value = delta.get(k)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("invalid_delta:" + label + ":" + k)
            if abs(value - (values["goals_only"][k] - values["historical_xg"][k])) > TOL:
                raise ValueError("published_delta_inconsistent:" + label + ":" + k)
    return n, {
        k: round(values["historical_xg"][k] - values["goals_only"][k], 8)
        for k in SCORES
    }


def _check_uncertainty(obj, name, *, n, observed):
    if (not isinstance(obj, dict) or
            obj.get("matches") != n or
            obj.get("delta_definition") != "goals_only minus historical_xg; positive favors historical_xg" or
            type(obj.get("replicates")) is not int or obj["replicates"] < 100 or
            not isinstance(obj.get("confidence_interval_95"), dict) or
            not isinstance(obj.get("observed_delta"), dict)):
        raise ValueError("uncertainty_denominator_or_semantics_invalid:" + name)
    output = {}
    for k in SCORES:
        interval = obj["confidence_interval_95"].get(k)
        observed_delta = obj["observed_delta"].get(k)
        if (not isinstance(interval, list) or len(interval) != 2 or
                any(type(x) not in (int, float) or not math.isfinite(x)
                    for x in interval) or interval[0] > interval[1] or
                type(observed_delta) not in (int, float) or
                not math.isfinite(observed_delta) or
                abs(observed_delta - observed[k]) > TOL):
            raise ValueError("uncertainty_interval_or_point_disagrees:" + name + ":" + k)
        output[k] = {
            "goals_minus_xg_observed": round(observed_delta, 8),
            "quoted_95pct_interval": interval,
            "interval_contains_zero": interval[0] <= 0 <= interval[1],
            "interval_source_is_retrospective_not_attested": True,
        }
    return output


def audit_historical_baseline(report, manifest):
    """Validate the complete already-published 7065-scorecard comparison.

    Require BOTH season- and league-wise exhaustive counts and consistent
    proper-score averages. No absent match is imputed. A stale newer raw
    archive is exposed rather than called an updated backtest.
    """
    if (not isinstance(report, dict) or not isinstance(manifest, dict) or
            not isinstance(manifest.get("scope"), dict) or
            not isinstance(manifest["scope"].get("leagues"), dict) or
            report.get("status") != "DIAGNOSTIC_ONLY_NOT_PRODUCTION_VALIDATION" or
            manifest.get("status") != "IMPORTED" or
            manifest.get("source_project") != "Understat" or
            manifest.get("raw_response_bytes_archived") is not True or
            report.get("test_seasons") != list(SEASONS[:-1]) or
            report.get("independent_holdout_season") != SEASONS[-1] or
            report.get("paired_predictions") != 7065 or
            type(report.get("xg_archive_records")) is not int or
            type(report.get("result_records")) is not int or
            type(report.get("matched_result_rows_with_valid_xg")) is not int or
            report["xg_archive_records"] < 1 or
            not 0 < report["matched_result_rows_with_valid_xg"] <= report["result_records"] or
            report["xg_archive_records"] != report["result_records"] or
            type(manifest.get("records_imported")) is not int or
            manifest["records_imported"] < report["xg_archive_records"] or
            set(manifest["scope"]["leagues"].values()) != set(LEAGUES) or
            not isinstance(report.get("by_season"), dict) or
            set(report["by_season"]) != set(SEASONS) or
            not isinstance(report.get("by_league"), dict) or
            set(report["by_league"]) != set(LEAGUES)):
        raise ValueError("paired_archive_scope_or_source_epoch_not_consistent")
    total, overall = _metrics_pair(report.get("overall"), label="overall")
    if total != report["paired_predictions"]:
        raise ValueError("paired_overall_denominator_mismatch")
    by_axis = {}
    for axis, keys in (("by_season", SEASONS), ("by_league", LEAGUES)):
        sub = report[axis]
        total_n = 0
        stats = {}
        for key in keys:
            n, delta = _metrics_pair(sub[key], label=axis+":"+key)
            total_n += n
            stats[key] = {"matches": n, "xg_minus_goals_only": delta}
        if total_n != total:
            raise ValueError("paired_axis_denominator_mismatch:" + axis)
        for method in METHODS:
            for score in (*SCORES, "direction_accuracy"):
                avg = math.fsum(sub[key][method]["matches"] * sub[key][method][score]
                                for key in keys) / total
                if abs(avg - report["overall"][method][score]) > TOL:
                    raise ValueError("paired_axis_mean_disagrees_with_overall:" + axis+":"+score)
        by_axis[axis] = stats
    # Historical coverage labels are *declared* and publisher clocks remain
    # unverified. Existing 2025-26 interval includes zero; do not assert a
    # prospective significant goals-only advantage.
    uncertainty = report.get("paired_uncertainty")
    if not isinstance(uncertainty, dict):
        raise ValueError("paired_uncertainty_missing")
    earlier = report["by_season"]
    nfit = sum(earlier[k]["goals_only"]["matches"] for k in SEASONS[:-1])
    if nfit + earlier[SEASONS[-1]]["goals_only"]["matches"] != total:
        raise ValueError("historical_split_denominator_mismatch")
    expected_fit = {
        k: math.fsum(
            earlier[s]["goals_only"]["matches"] *
            (earlier[s]["goals_only"][k] - earlier[s]["historical_xg"][k])
            for s in SEASONS[:-1]) / nfit
        for k in SCORES
    }
    expected_later = {
        k: earlier[SEASONS[-1]]["goals_only"][k] -
           earlier[SEASONS[-1]]["historical_xg"][k] for k in SCORES
    }
    ci = {
        "earlier_seasons": _check_uncertainty(
            uncertainty.get("all_test_seasons"), "earlier_seasons",
            n=nfit, observed=expected_fit),
        "2025_26_labeled_holdout": _check_uncertainty(
            uncertainty.get("independent_holdout_2025_26"), "2025_26",
            n=total-nfit, observed=expected_later)
    }
    goal_better_each_year = all(
        all(x > 0 for x in by_axis["by_season"][s]["xg_minus_goals_only"].values())
        for s in SEASONS)
    goal_better_each_league = all(
        all(x > 0 for x in by_axis["by_league"][l]["xg_minus_goals_only"].values())
        for l in LEAGUES)
    goals_better_overall = all(v > 0 for v in overall.values())
    missing_rows = manifest["records_imported"] - report["xg_archive_records"]
    return {
        "status": "PAIRED_RESEARCH_XG_BASELINE_REGRESSION_NOT_LIVE_CALIBRATION",
        "paired_historical_fixtures": total,
        "paired_earlier_seasons": nfit,
        "paired_2025_26_reported_holdout": total-nfit,
        "original_paired_xg_archive_rows": report["xg_archive_records"],
        "latest_archive_manifest_rows": manifest["records_imported"],
        "archive_rows_added_after_saved_paired_scorecard": missing_rows,
        "latest_raw_archive_was_not_replayed_by_this_check": True,
        "overall_xg_minus_goals_only_proper_score": overall,
        "score_deltas_positive_means_xg_worse": True,
        "goals_only_lower_both_losses_every_season": goal_better_each_year,
        "goals_only_lower_both_losses_every_league": goal_better_each_league,
        "research_xg_loses_both_overall_proper_scores": goals_better_overall,
        "xg_top_choice_accuracy_minus_goals_only": round(
            report["overall"]["historical_xg"]["direction_accuracy"] -
            report["overall"]["goals_only"]["direction_accuracy"], 8),
        "by_season": by_axis["by_season"],
        "by_league": by_axis["by_league"],
        "reported_uncertainty": ci,
        "2025_26_95pct_intervals_overlap_zero": all(
            item["interval_contains_zero"] for item in ci["2025_26_labeled_holdout"].values()),
        "different_method_scores_reported_on_identical_fixture_count": True,
        "original_per_fixture_prediction_bytes_re_verified_now": False,
        "archive_source_publication_times_verified": False,
        "new_untouched_forward_holdout_verified": False,
        "candidate_selection_or_weight_changes_allowed": False,
        "automatic_goals_only_replacement_performed": False,
        "strong_xg_only_direction_authorized": False,
        "model_or_market_outperformance_proven": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def _unique(pairs):
    d = {}
    for key, value in pairs:
        if key in d:
            raise ValueError("duplicate_json_key")
        d[key] = value
    return d


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--paired", type=Path,
                   default=Path("data/matches/xg_paired_backtest.json"))
    p.add_argument("--manifest", type=Path,
                   default=Path("data/matches/understat_xg_manifest.json"))
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    if args.output.exists():
        print("REPORT_ALREADY_EXISTS", file=sys.stderr)
        return 2
    try:
        raw_pair, raw_manifest = args.paired.read_bytes(), args.manifest.read_bytes()
        obj = audit_historical_baseline(
            json.loads(raw_pair, object_pairs_hook=_unique),
            json.loads(raw_manifest, object_pairs_hook=_unique))
        obj["source_file_sha256"] = {
            args.paired.name: hashlib.sha256(raw_pair).hexdigest(),
            args.manifest.name: hashlib.sha256(raw_manifest).hexdigest()}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(obj, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError, ZeroDivisionError) as exc:
        print("P21_PAIRED_BASELINE_AUDIT_BLOCKED:" + str(exc)[:320], file=sys.stderr)
        return 2
    print(json.dumps({
        "status": obj["status"],
        "paired_historical_fixtures": obj["paired_historical_fixtures"],
        "overall_xg_minus_goals_only_proper_score": obj["overall_xg_minus_goals_only_proper_score"],
        "archive_rows_added_after_saved_paired_scorecard": obj["archive_rows_added_after_saved_paired_scorecard"],
        "production_ready": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
