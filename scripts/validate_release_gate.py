#!/usr/bin/env python3
"""Build an explicit M99 release-gate report from committed audit artifacts.

This script distinguishes successful data/evaluation jobs from production readiness.
It never promotes missing pre-match features or incomplete evidence to PASS.
"""
from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
DATA = ROOT / "data/matches"
OUTPUT = DATA / "release_gate_audit.json"


def load_json(name: str) -> dict:
    path = DATA / name
    if not path.exists():
        return {"_missing": name}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"_invalid": f"{name}: {type(exc).__name__}: {exc}"}
    return value if isinstance(value, dict) else {"_invalid": f"{name}: expected JSON object"}


def main() -> int:
    model_source = (ROOT / "model.py").read_text(encoding="utf-8") if (ROOT / "model.py").exists() else ""
    version_match = re.search(r'^VERSION = "([^"]+)"', model_source, re.MULTILINE)
    module_line = version_match.group(1) if version_match else "UNKNOWN"
    if module_line.startswith("M100."):
        from scripts.m100_release_gate import build
        report = build(DATA)
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    quality = load_json("quality_audit.json")
    features = load_json("feature_availability_audit.json")
    holdout = load_json("independent_holdout_2025_26.json")
    market = load_json("market_odds_backtest.json")
    over_under = load_json("over_under_market_backtest.json")
    asian_handicap = load_json("asian_handicap_market_backtest.json")
    comparison = load_json("baseline_comparison_calibration.json")
    coverage = load_json("season_coverage_audit.json")
    manifest = load_json("historical_odds_manifest.json")
    odds_quality = load_json("historical_odds_quality_audit.json")
    provenance = load_json("prediction_provenance_audit.json")

    blockers: list[str] = []
    warnings: list[str] = []
    model_source = (ROOT / "model.py").read_text(encoding="utf-8") if (ROOT / "model.py").exists() else ""
    version_match = re.search(r'^VERSION = "([^"]+)"', model_source, re.MULTILINE)
    module_line = version_match.group(1) if version_match else "UNKNOWN"

    for name, obj in (
        ("quality_audit.json", quality),
        ("feature_availability_audit.json", features),
        ("independent_holdout_2025_26.json", holdout),
        ("market_odds_backtest.json", market),
        ("over_under_market_backtest.json", over_under),
        ("asian_handicap_market_backtest.json", asian_handicap),
        ("baseline_comparison_calibration.json", comparison),
        ("season_coverage_audit.json", coverage),
        ("historical_odds_manifest.json", manifest),
        ("historical_odds_quality_audit.json", odds_quality),
        ("prediction_provenance_audit.json", provenance),
    ):
        if "_missing" in obj:
            blockers.append(f"missing artifact: {name}")
        elif "_invalid" in obj:
            blockers.append(f"invalid artifact: {name}")

    records = quality.get("dataset_records", 0)
    if not isinstance(records, int) or records <= 0:
        blockers.append("no audited historical result records")

    if features.get("status") != "RESULTS_ONLY_LIMITED_FOR_PREDICTION":
        warnings.append("feature audit status is missing or changed; inspect manually")
    feature_groups = features.get("pre_match_feature_groups", {})
    required_groups = ("1x2_odds", "asian_handicap_odds", "over_under_odds", "xg", "injuries")
    unavailable = []
    for group in required_groups:
        item = feature_groups.get(group, {})
        if item.get("status") != "AVAILABLE" or item.get("complete_rows", 0) <= 0:
            unavailable.append(group)
    if unavailable:
        blockers.append("required historical pre-match features unavailable: " + ", ".join(unavailable))

    if not holdout.get("season_coverage_complete", False):
        blockers.append("independent 2025-26 holdout coverage incomplete")
    if not holdout.get("team_poisson", {}).get("matches", 0):
        blockers.append("no temporal holdout predictions for team-Poisson baseline")
    if not holdout.get("score_only", {}).get("matches", 0):
        blockers.append("no temporal holdout predictions for score-only baseline")

    odds_records = manifest.get("records_imported", 0)
    if not isinstance(odds_records, int) or odds_records <= 0:
        blockers.append("historical odds manifest has no imported records")

    # A row count alone is not proof that source archives are complete or auditable.
    sources = manifest.get("sources_imported", [])
    expected_sources = len(manifest.get("seasons_requested", [])) * len(manifest.get("leagues_requested", {}))
    if not isinstance(sources, list) or not sources:
        blockers.append("historical odds source-level import manifest missing")
    else:
        if expected_sources and len(sources) != expected_sources:
            blockers.append(
                f"historical odds source coverage incomplete: {len(sources)} of {expected_sources} source files"
            )
        bad_sources = [
            source for source in sources
            if not isinstance(source, dict)
            or source.get("status") != "imported"
            or not source.get("url")
            or not isinstance(source.get("sha256"), str)
            or re.fullmatch(r"[0-9a-fA-F]{64}", source.get("sha256", "")) is None
            or not isinstance(source.get("odds_rows_imported"), int)
            or isinstance(source.get("odds_rows_imported"), bool)
            or source.get("odds_rows_imported", -1) < 0
        ]
        if bad_sources:
            blockers.append(f"historical odds manifest has {len(bad_sources)} unauditable source entries")
        source_rows = sum(
            source.get("odds_rows_imported", 0) for source in sources
            if isinstance(source, dict)
            and isinstance(source.get("odds_rows_imported", 0), int)
            and not isinstance(source.get("odds_rows_imported", 0), bool)
        )
        if isinstance(odds_records, int) and source_rows != odds_records:
            blockers.append(
                f"historical odds row-count mismatch: manifest={odds_records}, source totals={source_rows}"
            )

    # Require the per-record timestamp audit as well as the source manifest claim.
    # A manifest boolean alone cannot prove each quote predates kickoff.
    if manifest.get("timestamped_pre_match_odds_verified") is not True:
        blockers.append("timestamped pre-match/closing odds have not been independently verified")
    timestamp_audit = odds_quality.get("timestamp_audit", {})
    if timestamp_audit.get("policy") != "strictly_before_kickoff_consistent_aliases_v1":
        blockers.append("historical odds timestamp audit lacks the strict pre-kickoff alias-consistency policy")
    for strict_count in ("quote_at_kickoff_rows", "conflicting_timestamp_alias_rows"):
        value = timestamp_audit.get(strict_count)
        if type(value) is not int or value != 0:
            blockers.append(f"historical odds timestamp audit {strict_count} is nonzero, missing or invalid")
    if timestamp_audit.get("status") != "VERIFIED_PRE_KICKOFF":
        blockers.append("historical odds per-record timestamp audit is not VERIFIED_PRE_KICKOFF")
    if odds_quality.get("records") != odds_records:
        blockers.append("historical odds timestamp audit record count does not match the manifest")
    for field in ("rows_with_quote_timestamp", "rows_with_kickoff_timestamp", "rows_with_both_timestamps"):
        if timestamp_audit.get(field) != odds_records:
            blockers.append(f"historical odds timestamp audit {field} does not cover every manifest record")
    # Reconcile independent timestamp counts; a claimed pass cannot hide uncounted rows.
    for field in ("missing_quote_timestamp_rows", "missing_kickoff_timestamp_rows"):
        value = timestamp_audit.get(field)
        if type(value) is not int or value != 0:
            blockers.append(f"historical odds timestamp audit {field} is nonzero, missing or invalid")
    verified_rows = timestamp_audit.get("verified_pre_kickoff_rows")
    if type(verified_rows) is not int or verified_rows != odds_records:
        blockers.append("historical odds verified pre-kickoff row count does not match manifest")
    invalid_ts = timestamp_audit.get("invalid_or_timezone_naive_timestamp_fields")
    if invalid_ts != 0:
        blockers.append("historical odds timestamp audit has invalid or timezone-naive timestamps")
    late_quotes = timestamp_audit.get("quote_after_kickoff_rows")
    if late_quotes != 0:
        blockers.append("historical odds timestamp audit has quotes after kickoff or missing count")
    if odds_quality.get("blockers"):
        blockers.append("historical odds quality audit reports structural blockers")

    if not market.get("unique_valid_matches_scored", 0):
        blockers.append("market-odds baseline has no valid joined matches")
    join_coverage = market.get("match_join_coverage_of_odds_records")
    if not isinstance(join_coverage, (int, float)) or isinstance(join_coverage, bool):
        blockers.append("market-odds join coverage metric missing or invalid")
    elif not math.isfinite(join_coverage) or not 0 <= join_coverage <= 1:
        blockers.append("market-odds join coverage metric is outside [0, 1]")
    elif join_coverage < 0.90:
        blockers.append(
            f"market-odds join coverage below 90% evidence threshold: {join_coverage:.2%}"
        )
    # The 1X2 report can also use identity-only joins when the archived date differs.
    # Keep those visible instead of treating them as exact-date matches.
    market_date_mismatch = market.get("date_mismatch_join_count", 0)
    if (not isinstance(market_date_mismatch, int) or isinstance(market_date_mismatch, bool)
            or market_date_mismatch < 0):
        blockers.append("market-odds date-mismatch join count missing or invalid")
    elif market_date_mismatch > 0:
        warnings.append(
            f"market_odds_backtest.json contains {market_date_mismatch} identity-only joins with date mismatch; inspect before using results"
        )

    # Require all three market reports to be freshly generated and internally joined.
    # Coverage here means odds rows linked to a result, not verified timestamp quality.
    for name, report, count_key, coverage_key in (
        ("over_under_market_backtest.json", over_under, "unique_valid_matches_scored",
         "match_join_coverage_of_eligible_over_under_rows"),
        ("asian_handicap_market_backtest.json", asian_handicap, "unique_valid_matches_scored",
         "match_join_coverage_of_eligible_handicap_rows"),
    ):
        if report.get(count_key, 0) <= 0:
            blockers.append(f"{name} has no valid joined matches")
        coverage_value = report.get(coverage_key)
        if (not isinstance(coverage_value, (int, float)) or isinstance(coverage_value, bool)
                or not math.isfinite(coverage_value) or not 0 <= coverage_value <= 1):
            blockers.append(f"{name} join coverage metric missing or invalid")
        elif coverage_value < 0.90:
            blockers.append(f"{name} join coverage below 90% evidence threshold: {coverage_value:.2%}")
        mismatch_count = report.get("date_mismatch_join_count", 0)
        if not isinstance(mismatch_count, int) or isinstance(mismatch_count, bool) or mismatch_count < 0:
            blockers.append(f"{name} date-mismatch join count missing or invalid")
        elif mismatch_count > 0:
            warnings.append(f"{name} contains {mismatch_count} identity-only joins with date mismatch; inspect before using results")

    same_fixture = market.get("same_fixture_model_comparison")
    if not isinstance(same_fixture, dict) or not same_fixture:
        blockers.append("market/model same-fixture comparison missing")
    else:
        team_comparison = same_fixture.get("team_poisson", {})
        market_metrics = team_comparison.get("market_odds", {})
        model_metrics = team_comparison.get("model_baseline", {})
        market_matches = team_comparison.get("matches", 0)
        model_matches = model_metrics.get("matches", 0)
        market_metric_matches = market_metrics.get("matches", 0)
        if (
            not market_matches
            or not model_matches
            or not market_metric_matches
            or market_matches != model_matches
            or market_matches != market_metric_matches
        ):
            blockers.append("market/model comparison does not prove metrics use identical eligible fixtures")

    # Prediction provenance is an explicit release artifact, not merely a side report.
    # Missing/blocked provenance must remain visible even if another report is stale.
    if provenance.get("status") == "PREDICTION_PROVENANCE_AUDIT_BLOCKED":
        blockers.append("frozen full-M99 prediction provenance audit is blocked")
        for item in provenance.get("blockers", []):
            if isinstance(item, str):
                blockers.append("prediction provenance: " + item)
    elif provenance.get("status") != "PREDICTION_PROVENANCE_STRUCTURE_PASS_WITH_TRUST_LIMITATION":
        blockers.append("prediction provenance audit status missing or unexpected")
    elif provenance.get("blockers"):
        blockers.append("prediction provenance audit reports blockers despite pass status")

    # A result-only baseline is not a full M99 engine evaluation.
    if holdout.get("model_scope") != "full_m99_engine":
        blockers.append("holdout does not contain frozen full-M99-engine predictions")
    if holdout.get("predictions_frozen_before_results") is not True:
        blockers.append("full-engine holdout predictions are not attested as frozen before outcomes")
    if coverage.get("warning_count", 0):
        warnings.append(f"season coverage audit reports {coverage['warning_count']} warning(s)")
    if comparison.get("status") != "COMPARISON_AND_CALIBRATION_DIAGNOSTIC_NOT_PRODUCTION_VALIDATION":
        warnings.append("baseline comparison status missing or unexpected")

    production_ready = len(blockers) == 0
    # This is a conservative evidence gate, not proof of profitability or deployment safety.
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "module_line": module_line,
        "status": "EVIDENCE_GATE_PASS_NOT_PROFITABILITY_VALIDATION" if production_ready else "PRODUCTION_GATE_CLOSED",
        "production_gate_open": production_ready,
        "historical_result_records": records if isinstance(records, int) else 0,
        "holdout_season": holdout.get("holdout_season"),
        "prediction_provenance_status": provenance.get("status"),
        "holdout_matches": holdout.get("team_poisson", {}).get("matches", 0),
        "historical_odds_records": odds_records if isinstance(odds_records, int) else 0,
        "market_audit_summary": {
            "1x2_matches": market.get("unique_valid_matches_scored", 0),
            "1x2_join_coverage": market.get("match_join_coverage_of_odds_records"),
            "1x2_date_mismatch_joins": market.get("date_mismatch_join_count"),
            "over_under_matches": over_under.get("unique_valid_matches_scored", 0),
            "over_under_join_coverage": over_under.get("match_join_coverage_of_eligible_over_under_rows"),
            "over_under_date_mismatch_joins": over_under.get("date_mismatch_join_count"),
            "asian_handicap_matches": asian_handicap.get("unique_valid_matches_scored", 0),
            "asian_handicap_join_coverage": asian_handicap.get("match_join_coverage_of_eligible_handicap_rows"),
            "asian_handicap_date_mismatch_joins": asian_handicap.get("date_mismatch_join_count"),
        },
        "blockers": blockers,
        "warnings": warnings,
        "required_next_evidence": [
            "independently verified timestamped pre-match odds and feature snapshots for the full engine",
            "historical xG and injury availability or explicit feature-ablation validation",
            "frozen full-engine predictions on a genuinely untouched temporal holdout",
            "calibration and market comparison on identical eligible fixtures",
            "separately predeclared ROI/CLV and staking-cost protocol before any profitability claim",
        ],
        "interpretation": "Passing this report only means listed evidence artifacts satisfy these mechanical checks. It does not prove profitability, full-engine validity, or safe automated betting.",
    }
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # Audit generation should be usable in CI even while the production gate is honestly closed.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

