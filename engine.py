"""Public M99 engine: evidence-gated pre-match entry and explicit diagnostics."""
from copy import deepcopy
import json
import math
from model import VERSION, analyze as _analyze
from market_validation.common import _instant
from prematch_contract import validate_prematch


def analyze_diagnostic(match):
    result = _analyze(match)
    result.update(analysis_mode="DIAGNOSTIC_ONLY", model_eligible=False, production_ready=False)
    return result


def analyze(match, *, analysis_at_utc=None, market_policy=None):
    try:
        state = deepcopy({"match": match, "policy": market_policy})
        gate = validate_prematch(state["match"], analysis_at_utc=analysis_at_utc, market_policy=state["policy"])
    except (ValueError, TypeError, RecursionError, OverflowError):
        gate = {"model_eligible": False, "issues": ["invalid_prematch_payload"], "production_ready": False}
    if not gate["model_eligible"]:
        return {"module": "M99 MultiSource Football Analysis", "version": VERSION,
                "status": "BLOCKED_PREMATCH_INPUTS", "direction": "NO_CALL", "probabilities": None,
                "analysis_mode": "PREMATCH_RECORD_GATE", "model_eligible": False,
                "production_ready": False, "input_gate": gate}
    row = state["match"]
    # Only validated feature fields reach the diagnostic core. Unchecked extra
    # metadata cannot inject team-rate or other optional feature structures.
    features = {k: deepcopy(row[k]) for k in ("competition", "home_team", "away_team", "odds_1x2",
                "xg_home", "xg_away", "totals", "asian_handicap", "injuries")}
    if "lineups" in row:
        features["lineups"] = deepcopy(row["lineups"])
    features["kickoff"] = row["kickoff_utc"]
    features["fixture_date"] = _instant(row["kickoff_utc"]).date().isoformat()
    features["historical_matches"] = [{k: item[k] for k in ("date", "league", "home_team", "away_team", "home_goals", "away_goals")}
                                       for item in row["historical_matches"]]
    try:
        result = _analyze(features)
        probabilities = result.get("probabilities") if isinstance(result, dict) else None
        if (not isinstance(result, dict) or result.get("status") != "ANALYZED"
                or not isinstance(probabilities, dict) or set(probabilities) != {"H", "D", "A"}
                or any(not isinstance(v, (int, float)) or isinstance(v, bool)
                       or not math.isfinite(v) or not 0 <= v <= 1 for v in probabilities.values())
                or abs(sum(probabilities.values()) - 1) > 0.0005):
            raise ValueError("core result must contain a finite normalized 1X2 distribution")
        json.dumps(result, allow_nan=False)
    except (ValueError, TypeError, OverflowError, RecursionError):
        return {"version": VERSION, "status": "BLOCKED_ENGINE_RESULT", "direction": "NO_CALL",
                "probabilities": None, "model_eligible": False, "production_ready": False,
                "input_gate": gate, "errors": ["nonfinite_or_invalid_diagnostic_result"]}
    result.update(analysis_mode="RECORD_VALIDATED_CORE_ANALYSIS", model_eligible=True,
                  production_ready=False, input_gate=gate,
                  engine_scope="GATED_CORE_NOT_VALIDATED_FULL_FEATURE_STACK",
                  probability_inputs=["prematch_forecast_xg", "reference_1x2_odds"],
                  context_features_reweight_probabilities=False)
    return result


analyze_prematch = analyze


def analyze_m100(envelope):
    """Independent historical-xG research entry; never enables production."""
    from m100_engine import analyze as research_analyze
    return research_analyze(envelope)


class PrematchPredictionModel:
    def predict(self, envelope):
        data = envelope if isinstance(envelope, dict) else {}
        if "target" in data or "history" in data:
            if "match" in data:
                return {"version": VERSION, "status": "BLOCKED_AMBIGUOUS_SCHEMA",
                        "direction": "NO_CALL", "production_ready": False,
                        "errors": ["do_not_mix_match_and_target_history_envelopes"]}
            return analyze_m100(data)
        return analyze(data.get("match"), analysis_at_utc=data.get("analysis_at_utc"), market_policy=data.get("market_policy"))


MODEL = PrematchPredictionModel()

def _historical_baseline_health():
    """Prevent a historical xG-only scorecard from being advertised as a win.

    This audits a repository-stored, RETROSPECTIVE, already-inspected paired
    goals-only comparison. It never changes or replaces an M100 forecast.
    Missing, malformed or stale artifacts cannot promote the model.
    """
    from pathlib import Path
    from scripts.m100_p21_baseline_dominance_gate import audit_historical_baseline
    base = Path(__file__).resolve().parent / "data" / "matches"
    try:
        scores = json.loads((base / "xg_paired_backtest.json").read_bytes())
        xg_manifest = json.loads((base / "understat_xg_manifest.json").read_bytes())
        checked = audit_historical_baseline(scores, xg_manifest)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return {"status": "BLOCKED_MISSING_OR_UNVERIFIED_HISTORICAL_BASELINE",
                "research_xg_outperformance_proven": False,
                "strong_model_direction_authorized": False,
                "production_ready": False}
    return {"status": checked["status"],
            "original_paired_samples": checked["paired_historical_fixtures"],
            "xg_minus_goals_only_proper_score":
                checked["overall_xg_minus_goals_only_proper_score"],
            "archive_row_gap_since_paired_scorecard":
                checked["archive_rows_added_after_saved_paired_scorecard"],
            "goals_only_won_both_historical_losses":
                checked["research_xg_loses_both_overall_proper_scores"],
            "reported_2025_26_ci_overlaps_zero":
                checked["2025_26_95pct_intervals_overlap_zero"],
            "research_xg_outperformance_proven": False,
            "strong_model_direction_authorized": False,
            "numerical_forecast_changed": False,
            "production_ready": False}


def _historical_tail_risk_health():
    """Surface *actual* overforecast of 4+/5+/6+/8+ totals, never tune it."""
    from pathlib import Path
    root = Path(__file__).resolve().parent / "data" / "matches"
    blocked = {"status": "BLOCKED_UNVERIFIED_HISTORICAL_TAIL_AUDIT",
               "rare_goal_tail_calibration_verified": False,
               "goal_tail_wager_or_confidence_authorized": False,
               "production_ready": False}
    try:
        current = json.loads((root / "m100_p23_tail_reliability_v8_replay_20261112.json").read_bytes())
        prior = json.loads((root / "m100_p22_full_archive_js_formula_replay_20261112.json").read_bytes())
        if (current.get("status") !=
                "P23_ACTUAL_GITHUB_RAW_BLOB_V8_RELIABILITY_AND_TAIL_RESEARCH_ONLY"
                or current.get("production_ready") is not False
                or current.get("original_rows") != 14635
                or current.get("scored") != prior.get("same_fixture_scored")
                or current.get("source_blob_sha") != prior.get("source_git_blob_sha")
                or current.get("not_verified", {}).get("original_python_p23_runner") is not True
                or set(current.get("scope", {})) != set(prior.get("by_league_1x2", {}))):
            raise ValueError("inconsistent_retrospective_tail_audit")
        models = current["descriptive_pooled"]["by_model"]
        xg = models["baseline"]["tail_events"]
        hybrid = models["goals_xg_blend_50"]["tail_events"]
        rate = {}
        for key in ("total_4plus", "total_5plus", "total_6plus", "total_8plus"):
            original, candidate = xg[key], hybrid[key]
            if (not isinstance(original, dict) or not isinstance(candidate, dict)
                    or original["observed_count"] != candidate["observed_count"]
                    or type(original["observed_count"]) is not int
                    or not 0 <= original["observed_count"] <= current["scored"]
                    or any(type(v) not in (int, float) or
                           not math.isfinite(v) or not 0 <= v <= 1 for v in (
                               original["mean_forecast"], original["observed_frequency"],
                               candidate["mean_forecast"], candidate["observed_frequency"]))
                    or abs(original["observed_frequency"] -
                           original["observed_count"] / current["scored"]) > 1e-7):
                raise ValueError("invalid_research_goal_tail_rates")
            rate[key] = {
                "xg_mean_forecast": original["mean_forecast"],
                "hybrid_mean_forecast": candidate["mean_forecast"],
                "observed_frequency": original["observed_frequency"],
                "observed_matches": original["observed_count"],
                "xg_forecast_exceeds_frequency":
                    original["mean_forecast"] > original["observed_frequency"],
                "hybrid_forecast_exceeds_frequency":
                    candidate["mean_forecast"] > original["observed_frequency"],
                "fewer_than_50_observed": original["observed_count"] < 50}
    except (OSError, ValueError, TypeError, KeyError,
            OverflowError, RecursionError, AttributeError):
        return blocked
    return {
        "status": "P23_RESEARCH_GOAL_TAIL_OVERFORECAST_AUDIT_ONLY",
        "historical_paired_matches": current["scored"],
        "periods_are_historical_not_a_live_holdout": True,
        "high_goal_thresholds": rate,
        "source_original_time_authenticated": False,
        "rare_goal_tail_calibration_verified": False,
        "goal_tail_wager_or_confidence_authorized": False,
        "numerical_forecast_changed": False,
        "production_ready": False,
    }




def _historical_p33_saved_v8_bias_health():
    """Reconcile recorded V8 tail rates without pretending a new archive run.

    Do not use these inspected labels to change the production score matrix.
    Missing, tampered, or changed aggregate evidence fails closed.
    """
    from pathlib import Path
    from scripts.m100_p33_v8_reliability_gate import verify_p33
    root = Path(__file__).resolve().parent / "data" / "matches"
    blocked = {
        "status": "BLOCKED_P33_V8_TAIL_BIAS_EVIDENCE",
        "historical_paired_fixtures_verified": 0,
        "live_goal_rate_adjustment_authorized": False,
        "source_gzip_decompressed_in_this_health_call": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }
    try:
        audit = verify_p33(
            (root / "m100_p23_tail_reliability_v8_replay_20261112.json").read_bytes(),
            (root / "m100_p22_full_archive_js_formula_replay_20261112.json").read_bytes(),
            (root / "m100_p33_v8_3657_tail_bias_reconciliation_20261117.json").read_bytes(),
        )
        if (audit["historical_paired_fixtures"] != 3657 or
                audit["independently_crosschecked_v8_event_cells"] != 162 or
                audit["main_pooled_xg_over2_5_excess_pp"] <= 0 or
                audit["production_ready"] is not False):
            return blocked
    except (OSError, ValueError, TypeError, KeyError, OverflowError,
            AttributeError, RecursionError):
        return blocked
    return {
        "status": "P33_SAVED_P22_P23_V8_TAIL_BIAS_RECONCILED_RESEARCH_ONLY",
        "historical_paired_fixtures_verified": 3657,
        "reconciled_event_cells": 162,
        "original_xg_over2_5_predicted_minus_observed_percentage_points":
            audit["main_pooled_xg_over2_5_excess_pp"],
        "recorded_source_data_reused_not_rerun": True,
        "source_gzip_decompressed_in_this_health_call": False,
        "independent_future_calibration_verified": False,
        "live_goal_rate_adjustment_authorized": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def _historical_archive_source_health():
    """Summarize the recorded P2.7 GitHub gzip audit; do not impersonate replay."""
    from pathlib import Path
    blocked = {
        "status": "P27_COMPRESSED_SOURCE_AUDIT_NOT_RECONCILED",
        "recorded_original_gzip_bodies_hashed": 0,
        "full_original_python_replay_completed": False,
        "source_gzip_bytes_rehashed_by_this_health_call": False,
        "untouched_forward_validation": False,
        "production_ready": False,
    }
    root = Path(__file__).resolve().parent / "data" / "matches"
    try:
        audit = json.loads((root /
            "m100_p27_github_compressed_bytes_audit_20261116.json").read_text(
                encoding="utf-8"))
        manifest = json.loads((root /
            "understat_source_archive_manifest.json").read_text(encoding="utf-8"))
        entries = audit.get("gzip_bodies")
        expected = manifest.get("entries")
        if (audit.get("status") !=
                "P27_45_GITHUB_COMPRESSED_ARCHIVE_BODIES_SHA256_VERIFIED_PARTIAL_SOURCE_GATE"
                or audit.get("gzip_bodies_read") != 45
                or audit.get("gzip_bodies_sha256_and_bytes_matched") != 45
                or audit.get("mismatched_gzip_bodies") != 0
                or audit.get("sum_verified_gzip_bytes") != 3668108
                or audit.get("declared_extracted_rows_in_original_source_manifest") != 14635
                or audit.get("original_jsonl_git_blob_sha_from_main_tree") !=
                   "5129d0b5e31e11bf983ac123f1440573b61849a0"
                or audit.get("original_gzip_bodies_decompressed_and_reparsed") is not False
                or audit.get("full_private_python_p22_p23_p25_p26_replay_executed") is not False
                or audit.get("production_ready") is not False
                or not isinstance(entries, list) or len(entries) != 45
                or not isinstance(expected, list) or len(expected) != 45):
            return blocked
        by_path = {row["archive_path"]: row for row in expected}
        seen = set()
        total = 0
        rows = 0
        for record in entries:
            path = record["path"]
            current = by_path.get(path)
            if (path in seen or not isinstance(current, dict) or
                    record["archive_sha256"] != current["archive_sha256"] or
                    record["archive_bytes"] != current["archive_bytes"] or
                    record["declared_rows"] != current["verified_imported_rows"]):
                return blocked
            seen.add(path)
            total += record["archive_bytes"]
            rows += record["declared_rows"]
        if (len(seen) != 45 or total != 3668108 or rows != 14635):
            return blocked
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return blocked
    return {
        "status": "P27_RECORDED_45_GITHUB_GZIP_SHA256_CHECKS_MATCH_ARCHIVE_MANIFEST",
        "recorded_original_gzip_bodies_hashed": 45,
        "recorded_compressed_gzip_bytes": 3668108,
        "manifest_claimed_extracted_rows": 14635,
        "full_original_python_replay_completed": False,
        "source_gzip_bytes_rehashed_by_this_health_call": False,
        "untouched_forward_validation": False,
        "production_ready": False,
    }


def health():
    baseline = _historical_baseline_health()
    tail_risk = _historical_tail_risk_health()
    return {
        "module": "M100 Football Research Analysis",
        "version": VERSION,
        "status": "DEGRADED",
        "production_ready": False,
        "reason": ("research xG has not demonstrated improvement over the "
                   "simpler goals-only baseline or market on verified untouched data"),
        "historical_baseline_challenger": baseline,
        "historical_goal_tail_risk": tail_risk,
        "research_p33_recorded_v8_bias": _historical_p33_saved_v8_bias_health(),
        "historical_compressed_source_integrity": _historical_archive_source_health(),
        "research_temporal_challenger_gate": {
            "status": "P25_CODE_AVAILABLE_FULL_ARCHIVE_REPLAY_NOT_VERIFIED",
            "train_period": "2024_25",
            "validation_period": "2025_26",
            "later_partial_period": "2026_27_through_2026_10_31",
            "eligible_model_families": ["baseline", "goals_only", "goals_xg_blend_50"],
            "original_archive_python_replay_completed": False,
            "forward_untouched_calibration_verified": False,
            "selection_applied_to_live_predictions": False,
            "new_parameter_weights_trained": False,
            "production_ready": False,
        },
        "research_1x2_shadow_calibration": {
            "status": "P28_CODE_AVAILABLE_FULL_45_SOURCE_PYTHON_REPLAY_UNVERIFIED",
            "three_candidate_models": ["baseline", "goals_only", "goals_xg_blend_50"],
            "train_period": "2024_25",
            "validation_period": "2025_26",
            "later_partial_period": "2026_27_through_2026_10_31",
            "fixed_train_only_class_intercept_shadow": True,
            "original_31x31_score_matrix_reweighted": False,
            "shadow_1x2_coherent_with_goals_and_asian": False,
            "official_predictions_recalibrated": False,
            "actual_original_archive_python_replay_verified": False,
            "genuine_uninspected_forward_holdout_passed": False,
            "any_betting_direction_authorized": False,
            "production_ready": False,
        },
        "research_joint_market_score_matrix": {
            "status": "P29_SOURCE_GATED_COHERENT_SCORE_MATRIX_CODE_NOT_FULLY_REPLAYED",
            "original_source_body_full_python_replay_confirmed": False,
            "original_14635_row_full_python_replay_confirmed": False,
            "historical_3657_case_joint_scoring_confirmed": False,
            "trained_2024_25_only_as_shadow": True,
            "recomputed_markets_from_same_matrix": [
                "1x2", "exact_score", "goal_totals", "both_teams_score",
                "asian_handicap"],
            "fixed_home_asian_lines": [-1.0, -0.25, 0.25, 1.0],
            "historical_synthetic_only_unit_tests_executed_here": False,
            "original_prematch_source_publisher_clock_authenticated": False,
            "independent_future_holdout_verified": False,
            "formal_model_weights_or_coefficients_changed": False,
            "betting_market_quotes_used": False,
            "production_ready": False,
        },
        "research_goal_shape_reliability": {
            "status": "P31_FOUR_CLASS_SCORE_RELIABILITY_CODE_NO_FULL_SOURCE_REPLAY",
            "fourclass_events": [
                "over_and_btts", "over_and_no_btts",
                "under_and_btts", "under_and_no_btts"],
            "unilateral_tail_events": ["one_sided_3plus", "one_sided_5plus"],
            "proper_scoring_and_date_league_grouping_available": True,
            "synthetic_isolated_python_tests_executed": True,
            "original_understat_45_gzip_python_source_replay_executed": False,
            "original_3657_case_python_replay_executed": False,
            "full_repository_unit_tests_executed": False,
            "postmatch_8_match_weights_fitted": False,
            "full_forward_pre_kickoff_source_authenticated": False,
            "official_model_parameters_changed": False,
            "selection_recommendation": "NO_CALL",
            "production_ready": False,
        },
        "research_goal_shape_diagnostics": {
            "status": "P30_ONE_SCORE_MATRIX_GOAL_SHAPE_DIAGNOSTIC_CODE_AVAILABLE",
            "single_matrix_events": [
                "over_2_5_and_btts_yes", "over_2_5_and_btts_no",
                "one_sided_3plus", "one_sided_5plus",
                "home_wins_by_3plus", "away_wins_by_3plus"],
            "eight_reviewed_2026_11_16_matches_one_sided_3plus": 4,
            "postmatch_sample_used_for_probability_reweighting": False,
            "actual_historical_3657_case_replay_completed": False,
            "full_private_repository_integration_tests_completed": False,
            "model_parameters_or_goal_means_modified": False,
            "bookmaker_quotes_or_lineups_used": False,
            "prediction_or_bet_authorized": False,
            "selection_recommendation": "NO_CALL",
            "production_ready": False,
        },
        "research_rate_robustness": {
            "status": "P24_UNFITTED_RATE_SENSITIVITY_AVAILABLE",
            "fixed_relative_goal_mean_stress": 0.15,
            "historical_fitted_parameter": False,
            "prospective_accuracy_verified": False,
            "market_value_verified": False,
            "model_weights_modified": False,
            "starting_lineups_used": False,
            "production_ready": False,
        },

        "required_inputs": ["complete core inputs, value-bound source/time evidence and independent same-line market quotes"],
        "default_entry": "engine.analyze (strict pre-match record gate)",
        "diagnostic_entry": "engine.analyze_diagnostic",
        "historical_research_entry": "engine.analyze_m100 / MODEL.predict(target/history envelope)",
    }

def audits():
    return {
        "version": VERSION,
        "input_validation": "STRICT",
        "market_weight_cap": 0.25,
        "historical_research_market_weight": 0.0,
        "market_weight_cap_scope": "legacy diagnostic core only",
        "missing_data_policy": "FAIL_CLOSED",
        "production_gate": "CLOSED",
        "default_prematch_gate": "REQUIRED",
    }

def data_status():
    return {
        "version": VERSION,
        "historical_results_archive": "available_in_repository",
        "historical_xg_adapter": "Understat current capture; historical availability unverified",
        "team_names_catalogue": "available_in_repository",
        "verified_live_xg_injury_feed": "not_configured",
        "starting_lineup_required": False,
        "timestamped_live_odds_feed": "not_configured",
        "production_ready": False,
    }
