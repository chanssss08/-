"""Check saved 3,657-fixture V8 tail-bias audit against immutable P2.2/P2.3.

This does NOT run the 45 original compressed sources or verify publication times.
It is a strict replay of previously archived aggregate evidence, not training.
"""
from __future__ import annotations

import hashlib
import json
import math

CANDIDATES = ("baseline", "goals_only", "goals_xg_blend_50")
EVENTS = ("over_2_5", "btts_yes", "total_4plus", "total_5plus",
          "total_6plus", "total_8plus")
PERIODS = ("2024_25", "2025_26", "2026_27_partial")
LEAGUES = ("england_premier_league", "spain_la_liga", "germany_bundesliga",
           "italy_serie_a", "france_ligue_1")
MATCHED = 3657
ROWS = 14635
SOURCE_BLOB = "5129d0b5e31e11bf983ac123f1440573b61849a0"
SUCCESS = "P33_RECONCILED_SAVED_V8_AGGREGATE_NOT_FULL_PYTHON_REPLAY"


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git_blob_sha1(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\x00" + raw).hexdigest()


def verify_p33(p23_raw, p22_raw, p33_raw):
    """Verify all 162 event records with original cached V8 aggregate bytes."""
    _require(all(type(item) is bytes for item in (p23_raw, p22_raw, p33_raw)),
             "p33_raw_source_bytes_required")
    try:
        p23, p22, p33 = (json.loads(raw) for raw in
                         (p23_raw, p22_raw, p33_raw))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("p33_invalid_source_json") from exc
    _require(all(isinstance(item, dict) for item in (p23, p22, p33)),
             "p33_source_objects_required")
    _require(p23.get("status") ==
             "P23_ACTUAL_GITHUB_RAW_BLOB_V8_RELIABILITY_AND_TAIL_RESEARCH_ONLY"
             and p22.get("status") ==
             "REAL_14635_ROW_V8_ARITHMETIC_REPLAY_NOT_PRIVATE_PYTHON_ACCEPTANCE"
             and p33.get("status") ==
             "P33_EXISTING_P23_V8_3657_CASE_TAIL_BIAS_RECONCILED_NOT_PYTHON_REPLAY"
             and p23.get("original_rows") == p22.get("archive_rows") ==
             p33.get("original_understat_jsonl_rows") == ROWS
             and p23.get("scored") == p22.get("same_fixture_scored") ==
             p33.get("matched_past_fixtures") == MATCHED
             and p23.get("source_blob_sha") == p22.get("source_git_blob_sha") ==
             p33.get("sources", {}).get("understat_jsonl_github_blob_sha") == SOURCE_BLOB
             and p33.get("sources", {}).get("p23_github_blob_sha") ==
             git_blob_sha1(p23_raw)
             and p33.get("sources", {}).get("p22_github_blob_sha") ==
             git_blob_sha1(p22_raw)
             and p23.get("production_ready") is p22.get("production_ready") is
             p33.get("production_ready") is False
             and p23.get("not_verified", {}).get("original_python_p23_runner") is True
             and p33.get("original_3657_case_python_run_executed_by_this_stage") is False
             and p33.get("historical_xg_available_before_original_kickoff_proven") is False
             and p33.get("total_over_btts_joint_intersection_not_identifiable_from_p23_aggregate") is True
             and p33.get("selection_recommendation") == "NO_CALL"
             and p33.get("original_45_gzip_bodies_revalidated_by_this_stage") is False
             and p33.get("facts_from_previous_executed_v8_replay_not_new_python_run") is True
             and p33.get("no_automatic_correction_factor_or_betting_conclusions") is True
             and p33.get("postmatch_eight_nations_league_matches_not_used_for_this_cohort") is True,
             "p33_invalid_or_promoted_historical_v8_source")
    _require(p33.get("candidate_models") == list(CANDIDATES) and
             p33.get("analyzed_events") == list(EVENTS),
             "p33_candidate_or_event_family_changed")
    _require(set(p33.get("by_period", {})) == set(PERIODS) and
             set(p33.get("by_league", {})) == set(LEAGUES),
             "p33_period_or_league_missing")
    scope = [("pooled", p23["descriptive_pooled"], p33["pooled"])]
    scope.extend((period, p23["descriptive_by_period"][period],
                  p33["by_period"][period]) for period in PERIODS)
    scope.extend((league, p23["descriptive_by_league"][league],
                  p33["by_league"][league]) for league in LEAGUES)
    checked = 0
    for name, original, snapshot in scope:
        _require(type(original["n"]) is int and original["n"] > 0 and
                 snapshot["n"] == original["n"] and
                 set(snapshot["by_model"]) == set(CANDIDATES),
                 "p33_cohort_denominator_drift:" + name)
        for model in CANDIDATES:
            old = original["by_model"][model]
            new = snapshot["by_model"][model]
            _require(old["n"] == original["n"] and
                     set(new["events"]) == set(EVENTS) and
                     all(new[out] == old[src] for out, src in (
                         ("accuracy", "accuracy"),
                         ("one_x_two_logloss", "logloss"),
                         ("one_x_two_brier", "brier"))),
                     "p33_original_model_results_changed:" + name)
            for event in EVENTS:
                item = old["tail_events"][event]
                new_item = new["events"][event]
                _require(type(item["observed_count"]) is int and
                         0 <= item["observed_count"] <= original["n"] and
                         set(new_item) == {
                             "n", "actual_positives", "actual_rate",
                             "mean_prediction", "prediction_minus_actual_pp",
                             "brier", "rare_fewer_than_50_positives"} and
                         new_item["n"] == original["n"] and
                         new_item["actual_positives"] == item["observed_count"] and
                         new_item["actual_rate"] == item["observed_frequency"] and
                         new_item["mean_prediction"] == item["mean_forecast"] and
                         new_item["brier"] == item["brier"] and
                         new_item["rare_fewer_than_50_positives"] is
                         (item["observed_count"] < 50) and
                         abs(new_item["actual_rate"] -
                             new_item["actual_positives"] / original["n"]) < 1e-7 and
                         abs(new_item["prediction_minus_actual_pp"] - 100 *
                             (item["mean_forecast"] - item["observed_frequency"])) < 0.00006,
                         "p33_model_event_rate_or_brier_drift:" + name + ":" + event)
                checked += 1
    _require(sum(p33["by_period"][p]["n"] for p in PERIODS) == MATCHED and
             sum(p33["by_league"][l]["n"] for l in LEAGUES) == MATCHED and
             all(p33["by_league"][l]["n"] ==
                 p22["by_league_1x2"][l]["n"] for l in LEAGUES),
             "p33_3657_case_census_not_reconciled")
    return {
        "status": SUCCESS, "historical_paired_fixtures": MATCHED,
        "independently_crosschecked_v8_event_cells": checked,
        "main_pooled_xg_over2_5_excess_pp":
            p33["pooled"]["by_model"]["baseline"]["events"]["over_2_5"]["prediction_minus_actual_pp"],
        "original_45_gzip_replayed_now": False,
        "real_prematch_data_availability_proven": False,
        "production_ready": False, "selection_recommendation": "NO_CALL",
    }
