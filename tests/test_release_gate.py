from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/validate_release_gate.py"
SPEC = importlib.util.spec_from_file_location("validate_release_gate", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def passing_artifacts():
    available = {"status": "AVAILABLE", "complete_rows": 10}
    return {
        "quality_audit.json": {"dataset_records": 100},
        "feature_availability_audit.json": {
            "status": "ALL_REQUIRED_FEATURES_AVAILABLE",
            "pre_match_feature_groups": {
                key: dict(available) for key in (
                    "1x2_odds", "asian_handicap_odds", "over_under_odds",
                    "xg", "lineups", "injuries",
                )
            },
        },
        "independent_holdout_2025_26.json": {
            "season_coverage_complete": True,
            "holdout_season": "2025-26",
            "model_scope": "full_m99_engine",
            "predictions_frozen_before_results": True,
            "team_poisson": {"matches": 100},
            "score_only": {"matches": 100},
        },
        "over_under_market_backtest.json": {
            "unique_valid_matches_scored": 85,
            "match_join_coverage_of_eligible_over_under_rows": 1.0,
            "date_mismatch_join_count": 0,
        },
        "asian_handicap_market_backtest.json": {
            "unique_valid_matches_scored": 80,
            "match_join_coverage_of_eligible_handicap_rows": 1.0,
            "date_mismatch_join_count": 0,
        },
        "market_odds_backtest.json": {
            "unique_valid_matches_scored": 90,
            "match_join_coverage_of_odds_records": 0.95,
            "same_fixture_model_comparison": {
                "team_poisson": {
                    "matches": 80,
                    "market_odds": {"matches": 80},
                    "model_baseline": {"matches": 80},
                },
            },
        },
        "baseline_comparison_calibration.json": {
            "status": "COMPARISON_AND_CALIBRATION_DIAGNOSTIC_NOT_PRODUCTION_VALIDATION",
        },
        "season_coverage_audit.json": {"warning_count": 0},
        "prediction_provenance_audit.json": {
            "status": "PREDICTION_PROVENANCE_STRUCTURE_PASS_WITH_TRUST_LIMITATION",
            "prediction_rows": 100,
            "blockers": [],
            "warnings": ["external timestamp attestation remains necessary"],
        },
        "historical_odds_quality_audit.json": {
            "status": "STRUCTURAL_AUDIT_PASS",
            "records": 90,
            "blockers": [],
            "timestamp_audit": {
                "status": "VERIFIED_PRE_KICKOFF",
                "rows_with_quote_timestamp": 90,
                "rows_with_kickoff_timestamp": 90,
                "rows_with_both_timestamps": 90,
                "missing_quote_timestamp_rows": 0,
                "missing_kickoff_timestamp_rows": 0,
                "verified_pre_kickoff_rows": 90,
                "invalid_or_timezone_naive_timestamp_fields": 0,
                "quote_after_kickoff_rows": 0,
                "quote_at_kickoff_rows": 0,
                "conflicting_timestamp_alias_rows": 0,
                "policy": "strictly_before_kickoff_consistent_aliases_v1",
            },
        },
        "historical_odds_manifest.json": {
            "records_imported": 90,
            "seasons_requested": ["2025-26"],
            "leagues_requested": {"test_league": "T1"},
            "timestamped_pre_match_odds_verified": True,
            "sources_imported": [{
                "status": "imported",
                "url": "https://example.invalid/test.csv",
                "sha256": "a" * 64,
                "odds_rows_imported": 90,
            }],
        },
    }


class ReleaseGateTests(unittest.TestCase):
    def run_audit(self, artifacts):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, value in artifacts.items():
                (root / name).write_text(json.dumps(value), encoding="utf-8")
            output = root / "release_gate_audit.json"
            captured = io.StringIO()
            (root / "model.py").write_text('VERSION = "M99.7.12"\n', encoding="utf-8")
            with patch.object(MODULE, "ROOT", root), patch.object(MODULE, "DATA", root), patch.object(MODULE, "OUTPUT", output):
                with contextlib.redirect_stdout(captured):
                    exit_code = MODULE.main()
            self.assertEqual(exit_code, 0)
            return json.loads(output.read_text(encoding="utf-8"))

    def test_blocked_prediction_provenance_keeps_gate_closed(self):
        artifacts = passing_artifacts()
        artifacts["prediction_provenance_audit.json"] = {
            "status": "PREDICTION_PROVENANCE_AUDIT_BLOCKED",
            "blockers": ["frozen full-M99 prediction JSONL is missing"],
        }
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("frozen full-M99 prediction provenance audit is blocked", report["blockers"])
        self.assertIn("prediction provenance: frozen full-M99 prediction JSONL is missing", report["blockers"])

    def test_missing_prediction_provenance_artifact_keeps_gate_closed(self):
        artifacts = passing_artifacts()
        del artifacts["prediction_provenance_audit.json"]
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("missing artifact: prediction_provenance_audit.json", report["blockers"])

    def test_missing_optional_lineups_does_not_block_release_evidence(self):
        artifacts = passing_artifacts()
        artifacts["feature_availability_audit.json"]["pre_match_feature_groups"]["lineups"] = {
            "status": "NOT_AVAILABLE", "complete_rows": 0,
        }
        report = self.run_audit(artifacts)
        self.assertFalse(any(
            "required historical pre-match features unavailable" in item and "lineups" in item
            for item in report["blockers"]
        ))
        self.assertTrue(report["production_gate_open"])

    def test_missing_injuries_still_blocks_release_evidence(self):
        artifacts = passing_artifacts()
        artifacts["feature_availability_audit.json"]["pre_match_feature_groups"]["injuries"] = {
            "status": "NOT_AVAILABLE", "complete_rows": 0,
        }
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertTrue(any("injuries" in item for item in report["blockers"]))

    def test_false_verified_timestamp_count_cannot_open_gate(self):
        artifacts = passing_artifacts()
        artifacts["historical_odds_quality_audit.json"]["timestamp_audit"]["verified_pre_kickoff_rows"] = 89
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertTrue(any("verified pre-kickoff row count" in x for x in report["blockers"]))

    def test_missing_timestamp_counts_cannot_open_gate(self):
        artifacts = passing_artifacts()
        del artifacts["historical_odds_quality_audit.json"]["timestamp_audit"]["missing_quote_timestamp_rows"]
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])

    def test_missing_prematch_features_keep_gate_closed(self):
        artifacts = passing_artifacts()
        for key in artifacts["feature_availability_audit.json"]["pre_match_feature_groups"]:
            artifacts["feature_availability_audit.json"]["pre_match_feature_groups"][key] = {
                "status": "NOT_AVAILABLE", "complete_rows": 0,
            }
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertEqual(report["status"], "PRODUCTION_GATE_CLOSED")
        self.assertTrue(any("required historical pre-match features unavailable" in x
                            for x in report["blockers"]))

    def test_complete_evidence_opens_mechanical_gate_not_profitability_claim(self):
        report = self.run_audit(passing_artifacts())
        self.assertTrue(report["production_gate_open"])
        self.assertEqual(report["status"], "EVIDENCE_GATE_PASS_NOT_PROFITABILITY_VALIDATION")
        self.assertIn("does not prove profitability", report["interpretation"])

    def test_unverified_per_record_odds_timestamps_keep_gate_closed(self):
        artifacts = passing_artifacts()
        artifacts["historical_odds_manifest.json"]["timestamped_pre_match_odds_verified"] = True
        artifacts["historical_odds_quality_audit.json"]["timestamp_audit"]["status"] = "NOT_VERIFIABLE"
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("historical odds per-record timestamp audit is not VERIFIED_PRE_KICKOFF", report["blockers"])

    def test_timestamp_audit_claim_cannot_pass_with_incomplete_row_coverage(self):
        artifacts = passing_artifacts()
        artifacts["historical_odds_quality_audit.json"]["timestamp_audit"]["rows_with_both_timestamps"] = 89
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn(
            "historical odds timestamp audit rows_with_both_timestamps does not cover every manifest record",
            report["blockers"],
        )

    def test_missing_historical_odds_quality_audit_keeps_gate_closed(self):
        artifacts = passing_artifacts()
        del artifacts["historical_odds_quality_audit.json"]
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("missing artifact: historical_odds_quality_audit.json", report["blockers"])

    def test_odds_source_row_count_mismatch_is_a_blocker(self):
        artifacts = passing_artifacts()
        artifacts["historical_odds_manifest.json"]["sources_imported"][0]["odds_rows_imported"] = 89
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertTrue(any("historical odds row-count mismatch" in x for x in report["blockers"]))

    def test_missing_asian_handicap_or_over_under_report_keeps_gate_closed(self):
        for missing_name in ("asian_handicap_market_backtest.json", "over_under_market_backtest.json"):
            artifacts = passing_artifacts()
            del artifacts[missing_name]
            report = self.run_audit(artifacts)
            self.assertFalse(report["production_gate_open"])
            self.assertTrue(any(f"missing artifact: {missing_name}" in x for x in report["blockers"]))

    def test_date_mismatch_market_joins_are_reported_as_warning(self):
        artifacts = passing_artifacts()
        artifacts["asian_handicap_market_backtest.json"]["date_mismatch_join_count"] = 2
        report = self.run_audit(artifacts)
        self.assertTrue(any("asian_handicap_market_backtest.json contains 2 identity-only joins" in x
                            for x in report["warnings"]))

    def test_date_mismatch_1x2_joins_are_reported_as_warning(self):
        artifacts = passing_artifacts()
        artifacts["market_odds_backtest.json"]["date_mismatch_join_count"] = 3
        report = self.run_audit(artifacts)
        self.assertEqual(report["market_audit_summary"]["1x2_date_mismatch_joins"], 3)
        self.assertTrue(any("market_odds_backtest.json contains 3 identity-only joins" in x
                            for x in report["warnings"]))

    def test_invalid_1x2_date_mismatch_count_is_a_blocker(self):
        artifacts = passing_artifacts()
        artifacts["market_odds_backtest.json"]["date_mismatch_join_count"] = True
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("market-odds date-mismatch join count missing or invalid", report["blockers"])

    def test_unattested_full_engine_holdout_is_a_blocker(self):
        artifacts = passing_artifacts()
        artifacts["independent_holdout_2025_26.json"]["model_scope"] = "result_only_baselines"
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("holdout does not contain frozen full-M99-engine predictions", report["blockers"])

    def test_market_model_metrics_must_use_same_fixture_count(self):
        artifacts = passing_artifacts()
        artifacts["market_odds_backtest.json"]["same_fixture_model_comparison"]["team_poisson"]["market_odds"]["matches"] = 79
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("market/model comparison does not prove metrics use identical eligible fixtures", report["blockers"])

    def test_malformed_odds_source_entry_is_a_blocker_not_a_crash(self):
        artifacts = passing_artifacts()
        artifacts["historical_odds_manifest.json"]["sources_imported"] = ["not-an-object"]
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("historical odds manifest has 1 unauditable source entries", report["blockers"])

    def test_non_hex_source_hash_is_a_blocker(self):
        artifacts = passing_artifacts()
        artifacts["historical_odds_manifest.json"]["sources_imported"][0]["sha256"] = "z" * 64
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("historical odds manifest has 1 unauditable source entries", report["blockers"])

    def test_boolean_source_row_count_is_a_blocker(self):
        artifacts = passing_artifacts()
        artifacts["historical_odds_manifest.json"]["sources_imported"][0]["odds_rows_imported"] = True
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("historical odds manifest has 1 unauditable source entries", report["blockers"])

    def test_low_market_join_coverage_is_a_blocker(self):
        artifacts = passing_artifacts()
        artifacts["market_odds_backtest.json"]["match_join_coverage_of_odds_records"] = 0.879
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn(
            "market-odds join coverage below 90% evidence threshold: 87.90%",
            report["blockers"],
        )

    def test_zero_odds_records_is_a_blocker(self):
        artifacts = passing_artifacts()
        artifacts["historical_odds_manifest.json"]["records_imported"] = 0
        report = self.run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertIn("historical odds manifest has no imported records", report["blockers"])


    def test_legacy_timestamp_audit_cannot_open_gate(self):
        artifacts = passing_artifacts()
        del artifacts["historical_odds_quality_audit.json"]["timestamp_audit"]["policy"]
        self.assertFalse(self.run_audit(artifacts)["production_gate_open"])

    def test_equal_kickoff_or_conflicting_timestamp_evidence_blocks_gate(self):
        for field in ("quote_at_kickoff_rows", "conflicting_timestamp_alias_rows"):
            artifacts = passing_artifacts()
            artifacts["historical_odds_quality_audit.json"]["timestamp_audit"][field] = 1
            self.assertFalse(self.run_audit(artifacts)["production_gate_open"])

    def test_missing_strict_timestamp_counters_cannot_open_gate(self):
        for field in ("quote_at_kickoff_rows", "conflicting_timestamp_alias_rows"):
            artifacts = passing_artifacts()
            del artifacts["historical_odds_quality_audit.json"]["timestamp_audit"][field]
            self.assertFalse(self.run_audit(artifacts)["production_gate_open"])


if __name__ == "__main__":
    unittest.main()

