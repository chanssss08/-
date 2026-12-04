"""Run M100 research/schedule regressions offline, including on Windows.

No GitHub Actions quota, network, model calibration, real fixture acquisition,
or betting recommendation is needed. Results test SOFTWARE only; even a green
report cannot certify forecast accuracy or complete pre-match source coverage.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = (
    "test_historical_model.py",
    "test_m100_opponent_strength_candidate.py",
    "test_m100_archive_challenger_benchmark.py",
    "test_m100_model_bias_audit.py",
    "test_m100_goal_tail_stress.py",
    "test_m100_handicap_proper_scores.py",
    "test_m100_score_tail_full_archive_compare.py",
    "test_m100_total_tail_paired_replay.py",
    "test_m100_engine.py",
    "test_m100_cup_context_guard.py",
    "test_m100_cup_chat_recap_validation.py",
    "test_m100_p21_baseline_dominance_gate.py",
    "test_m100_p21_engine_baseline_health.py",
    "test_m100_p22_three_model_full_archive_replay.py",
    "test_m100_p23_reliability_tail_audit.py",
    "test_m100_p23_health_goal_tail.py",
    "test_m100_rate_robustness.py",
    "test_m100_p25_temporal_challenger_gate.py",
    "test_m100_p25_full_archive_chronological_replay.py",
    "test_m100_draft_consistency.py",
    "test_m100_draft_support.py",
    "test_m100_schedule_congestion.py",
    "test_m100_schedule_fatigue_stress.py",
    "test_m100_component_ablation.py",
    "test_m100_component_temporal_replication.py",
    "test_m100_paired_block_uncertainty.py",
    "test_m100_xg_source_integrity_gate.py",
    "test_m100_class_event_bias_audit.py",
    "test_m100_p18_forward_backlog_gate.py",
    "test_extract_espn_completed_schedule.py",
    "test_capture_espn_schedule_history.py",
    "test_m100_batch_schedule_capture.py",
    "test_m100_source_coverage_audit.py",
    "test_m100_windows_forward_runner.py",
    "test_m100_windows_postmatch_runner.py",
    "test_m100_windows_postmatch_owner_scope.py",
    "test_m100_durable_frozen_forecast_archive.py",
    "test_m100_restore_durable_frozen_run.py",
    "test_m100_forward_lifecycle_freshness.py",
)
COMPILE = (
    "m100_engine.py",
    "m100_cup_context_guard.py",
    "scripts/m100_cup_chat_recap_validation.py",
    "scripts/m100_p21_baseline_dominance_gate.py",
    "scripts/m100_p22_goals_candidates.py",
    "scripts/m100_p22_three_model_full_archive_replay.py",
    "scripts/m100_p23_reliability_tail_audit.py",
    "scripts/m100_p23_full_archive_tail_replay.py",
    "m100_goal_tail_stress.py",
    "m100_rate_robustness.py",
    "scripts/m100_p25_temporal_challenger_gate.py",
    "scripts/m100_p25_full_archive_chronological_replay.py",
    "m100_handicap_proper_scores.py",
    "scripts/m100_score_tail_full_archive_compare.py",
    "scripts/m100_total_tail_paired_replay.py",
    "historical_model.py",
    "research_dynamic_xg.py",
    "forecast_robustness.py",
    "scripts/m100_archive_challenger_benchmark.py",
    "scripts/m100_model_bias_audit.py",
    "m100_draft_support.py",
    "m100_schedule_congestion.py",
    "m100_schedule_fatigue_stress.py",
    "m100_paired_block_uncertainty.py",
    "scripts/m100_component_ablation.py",
    "scripts/m100_component_temporal_replication.py",
    "scripts/m100_xg_source_integrity_gate.py",
    "scripts/m100_class_event_bias_audit.py",
    "scripts/m100_p18_forward_backlog_gate.py",
    "scripts/understat_source_archive.py",
    "scripts/audit_conversation_reviews.py",
    "scripts/capture_source_snapshot.py",
    "scripts/extract_espn_completed_schedule.py",
    "scripts/capture_espn_schedule_history.py",
    "scripts/m100_batch_schedule_capture.py",
    "scripts/m100_source_coverage_audit.py",
    "scripts/m100_windows_forward_runner.py",
    "scripts/m100_windows_postmatch_runner.py",
    "scripts/m100_durable_frozen_forecast_archive.py",
    "scripts/m100_restore_durable_frozen_run.py",
    "scripts/m100_forward_lifecycle_freshness.py",
)


def acceptance(*, root=ROOT, patterns=PATTERNS):
    """Make test executions and all blockers explicit; never claim CI passed."""
    root = Path(root).resolve()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    testdir = str(root / "tests")
    if testdir not in sys.path:
        sys.path.insert(0, testdir)
    issues = []
    if not isinstance(patterns, (tuple, list)) or not patterns:
        issues.append("empty_or_invalid_test_pattern_list")
        patterns = ()
    elif (any(not isinstance(pat, str) or not pat.startswith("test_")
              or not pat.endswith(".py") or Path(pat).name != pat
              for pat in patterns) or len(set(patterns)) != len(patterns)):
        issues.append("invalid_or_duplicate_test_pattern")
        patterns = ()
    input_hashes = {}
    for relative in COMPILE:
        path = root / relative
        try:
            content = path.read_bytes()
            compile(content, str(path), "exec")
            input_hashes[relative] = hashlib.sha256(content).hexdigest()
        except (OSError, SyntaxError, ValueError, TypeError) as exc:
            issues.append(f"source_compile_failed:{relative}:{type(exc).__name__}:{exc}")
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    discovered = {}
    test_hashes = {}
    for pat in patterns:
        path = root / "tests" / pat
        if not path.is_file():
            issues.append("test_file_missing:" + pat)
            continue
        test_hashes[pat] = hashlib.sha256(path.read_bytes()).hexdigest()
        sub = loader.discover(start_dir=testdir, pattern=pat, top_level_dir=testdir)
        count = sub.countTestCases()
        discovered[pat] = count
        if count == 0:
            issues.append("zero_tests_discovered:" + pat)
        suite.addTests(sub)
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    if result.testsRun == 0:
        issues.append("no_tests_executed")
    if result.testsRun != sum(discovered.values()):
        issues.append("discovered_vs_executed_test_count_mismatch")
    if result.skipped:
        issues.append(f"test_cases_skipped:{len(result.skipped)}")
    return {
        "status": "OFFLINE_REGRESSION_PASS_NOT_MODEL_VALIDATION"
            if result.wasSuccessful() and not issues else "OFFLINE_REGRESSION_BLOCKED",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": sys.version.split()[0],
        "tests_discovered_by_file": discovered,
        "tests_executed": result.testsRun,
        "failures": [{"test": str(case), "traceback": tb[-3500:]}
                     for case, tb in result.failures],
        "errors": [{"test": str(case), "traceback": tb[-3500:]}
                   for case, tb in result.errors],
        "skipped": [{"test": str(case), "reason": reason}
                    for case, reason in result.skipped],
        "issues": issues,
        "compiled_source_sha256": input_hashes,
        "discovered_test_sha256": test_hashes,
        "test_log": output.getvalue()[-30000:],
        "real_match_predictions_evaluated": 0,
        "source_publisher_authenticated": False,
        "full_cohort_accuracy_validated": False,
        "model_weights_modified": False,
        "production_ready": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path,
                        help="New JSON report path; existing reports not overwritten")
    args = parser.parse_args(argv)
    if args.report.exists():
        print("REPORT_ALREADY_EXISTS; choose new audit filename", file=sys.stderr)
        return 2
    try:
        report = acceptance()
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
    except (OSError, TypeError, ValueError, ImportError) as exc:
        print("OFFLINE_ACCEPTANCE_BLOCKED:" + str(exc)[:400], file=sys.stderr)
        return 2
    print(json.dumps({key: report[key] for key in
                      ("status", "tests_executed", "tests_discovered_by_file",
                       "issues", "production_ready")},
                     ensure_ascii=False, indent=2))
    return 0 if report["status"] == "OFFLINE_REGRESSION_PASS_NOT_MODEL_VALIDATION" else 1


if __name__ == "__main__":
    raise SystemExit(main())
