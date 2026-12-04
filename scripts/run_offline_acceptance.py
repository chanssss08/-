"""Offline M100 validation entry; no GitHub Actions or paid runner needed.

Run from a complete repository checkout: python scripts/run_offline_acceptance.py
Uses only the Python standard library. Does not claim prospective validity.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

# Support both "python scripts/run_offline_acceptance.py" and normal package
# imports by the unittest suite, without needing a pip install or paid CI.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def check_release_report(root: Path) -> tuple[bool, str]:
    path = root / "data/matches/release_gate_audit.json"
    if not path.is_file():
        return False, "missing_release_gate_audit"
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, OSError):
        return False, "invalid_release_gate_audit"
    if not isinstance(report, dict):
        return False, "invalid_release_gate_structure"
    if report.get("production_gate_open") is not False:
        return False, "production_status_not_explicitly_closed"
    if report.get("status") != "PRODUCTION_GATE_CLOSED":
        return False, "production_gate_state_mismatch"
    planned, scored = report.get("planned_matches"), report.get("scored_matches")
    if (type(planned) is not int or type(scored) is not int
            or planned < 1 or not 0 <= scored <= planned):
        return False, "invalid_prospective_cohort_counts"
    blockers = report.get("blockers")
    if (not isinstance(blockers, list) or not blockers
            or any(not isinstance(b, str) or not b.strip() for b in blockers)):
        return False, "missing_or_invalid_production_blockers"
    if (scored < planned and
            report.get("research_cohort_admission") ==
                "COMPLETE_BYTE_BOUND_UNAUTHENTICATED_RESEARCH"):
        return False, "partial_cohort_claims_complete_admission"
    if report.get("untouched_holdout_verified") is True and scored < planned:
        return False, "incomplete_cohort_claims_untouched_holdout"
    return True, "research_production_gate_correctly_closed"


def run_acceptance(root: Path, *, output: Path,
                   p31_full_replay: bool = False,
                   p31_output: Path | None = None,
                   p31_data_root: Path | None = None,
                   p31_reference_p22: Path | None = None,
                   p41_forward_evidence: bool = False,
                   p41_output: Path | None = None) -> int:
    root = root.resolve()
    output = output.resolve()
    # Each report must be a distinct audit artifact; never silently replace
    # an older success or failure after model source or tests change.
    if output.exists():
        return 2
    if type(p31_full_replay) is not bool:
        raise ValueError("invalid_p31_full_replay_flag")
    if type(p41_forward_evidence) is not bool:
        raise ValueError("invalid_p41_forward_evidence_flag")
    if not (root / "engine.py").is_file() or not (root / "model.py").is_file():
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as stream:
            json.dump({
                "scope": "OFFLINE_CODE_GATE_AND_OPTIONAL_P31_ORIGINAL_SOURCE_REPLAY",
                "production_validated": False,
                "all_checks_passed": False,
                "p31_full_original_source_replay": {
                    "requested": p31_full_replay,
                    "status": "NOT_RUN_MISSING_ENGINE_OR_MODEL",
                    "selection_recommendation": "NO_CALL",
                    "production_ready": False,
                },
                "steps": [{"name": "repository_identity", "returncode": 1,
                           "reason": "missing_engine_or_model"}]
            }, stream, indent=2)
            stream.write("\n")
        return 1
    run_all_tests = (
        "import sys,unittest; "
        "loader=unittest.TestLoader(); "
        "suite=loader.discover('tests',pattern='test_*.py'); "
        "result=unittest.TextTestRunner(verbosity=1).run(suite); "
        "print('tests_run:',result.testsRun,'skipped:',len(result.skipped),"
        "'discovery_errors:',loader.errors); "
        "sys.exit(0 if result.wasSuccessful() and result.testsRun>0 "
        "and not result.skipped and not loader.errors else 1)"
    )
    commands = [
        ("test_discovery", [sys.executable, "-c",
           "import unittest,sys; loader=unittest.TestLoader(); suite=loader.discover('tests',pattern='test_*.py'); n=suite.countTestCases(); print(n); print('discovery_errors:',loader.errors); sys.exit(0 if n and not loader.errors else 1)"]),
        ("compileall", [sys.executable, "-m", "compileall", "-q", "-x", r"(^|/)(\.git|\.venv|venv)/", str(root)]),
        ("unit_tests", [sys.executable, "-c", run_all_tests]),
    ]
    report = {"scope": "OFFLINE_CODE_GATE_AND_OPTIONAL_P31_ORIGINAL_SOURCE_REPLAY",
              "production_validated": False,
              "root": str(root), "steps": [],
              "p31_full_original_source_replay": {
                  "requested": p31_full_replay,
                  "status": "PENDING" if p31_full_replay else "NOT_REQUESTED",
                  "production_ready": False,
                  "selection_recommendation": "NO_CALL",
              }}
    for name, command in commands:
        try:
            proc = subprocess.run(command, cwd=root, text=True, capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=900, check=False)
            status = {"name": name, "returncode": proc.returncode,
                      "stdout_tail": proc.stdout[-5000:],
                      "stderr_tail": proc.stderr[-5000:]}
        except (OSError, subprocess.TimeoutExpired) as exc:
            status = {"name": name, "returncode": 1, "error": type(exc).__name__}
        report["steps"].append(status)
    ok, reason = check_release_report(root)
    report["steps"].append({"name": "release_report_gate", "returncode": 0 if ok else 1,
                             "reason": reason})
    # Evidence metrics must be shown separately from code regression results.
    # Never convert a correctly closed release gate into production approval.
    if ok:
        evidence = json.loads((root / "data/matches/release_gate_audit.json").read_text(encoding="utf-8"))
        planned, scored = evidence.get("planned_matches"), evidence.get("scored_matches")
        report["prospective_evidence"] = {
            "planned_matches": planned,
            "official_scored_matches": scored,
            "research_cohort_admission": evidence.get("research_cohort_admission"),
            "untouched_holdout_verified": evidence.get("untouched_holdout_verified") is True,
            "blockers": evidence.get("blockers", []),
            "production_ready": False,
        }
    # Optional P4.1 audit of the entire forward registry, not the selected 34
    # cases alone. This is metadata/first-score reconciliation, not production
    # eligibility, and must never backfill 16 missing original freezes.
    if p41_forward_evidence:
        source_output = (Path(p41_output) if p41_output is not None else
                         root / "data/matches/m100_p41_forward_evidence_offline.json").resolve()
        requested_p31_output = ((Path(p31_output) if p31_output is not None else
                                 root / "data/matches/m100_p31_full_source_offline_acceptance.json")
                                .resolve() if p31_full_replay else None)
        if source_output == output or source_output == requested_p31_output:
            p41_step = {"name": "p41_forward_cohort_identity", "returncode": 2,
                        "reason": "p41_parent_or_child_report_paths_must_differ"}
        elif not all(x["returncode"] == 0 for x in report["steps"]):
            p41_step = {"name": "p41_forward_cohort_identity", "returncode": 1,
                        "reason": "p41_not_run_prior_offline_checks_failed"}
        else:
            from scripts.m100_p41_forward_evidence_gate import main as run_p41
            returncode = run_p41(["--root", str(root), "--output", str(source_output)])
            try:
                p41_child = json.loads(source_output.read_text(encoding="utf-8"))
            except (ValueError, OSError, UnicodeError):
                p41_child = {"status": "P41_INVALID_OR_ABSENT_RESEARCH_REPORT"}
                returncode = 1
            p41_step = {"name": "p41_forward_cohort_identity", "returncode": returncode,
                        "reason": p41_child.get("status"),
                        "registered": p41_child.get("registered_unique_fixtures"),
                        "original_frozen": p41_child.get("original_frozen_forecast_records"),
                        "first_scored": p41_child.get("first_scored_subset_records"),
                        "report_path": str(source_output),
                        "production_ready": False}
        report["steps"].append(p41_step)
        report["p41_forward_evidence"] = {
            "requested": True, "status": p41_step.get("reason"),
            "returncode": p41_step["returncode"],
            "complete_source_authenticated_prospective_cohort": False,
            "production_ready": False, "selection_recommendation": "NO_CALL",
        }
    # Do not spend hours replaying the original 45 gzips if any prerequisite
    # test, compiler check or correctly-closed production gate has failed.
    # Run P3.1 only once: it already invokes all original P2.7-P2.9 gates.
    if p31_full_replay:
        source_output = (Path(p31_output) if p31_output is not None else
                         root / "data/matches/m100_p31_full_source_offline_acceptance.json").resolve()
        source_data = (Path(p31_data_root) if p31_data_root is not None else
                       root / "data/matches").resolve()
        if source_output == output:
            step = {"name": "p31_full_original_source_fourclass_replay",
                    "returncode": 2,
                    "reason": "p34_parent_child_report_paths_must_differ",
                    "production_ready": False, "selection_recommendation": "NO_CALL"}
        elif not all(x["returncode"] == 0 for x in report["steps"]):
            step = {"name": "p31_full_original_source_fourclass_replay",
                    "returncode": 1,
                    "reason": "p34_not_run_prior_offline_checks_failed",
                    "production_ready": False, "selection_recommendation": "NO_CALL"}
        else:
            from scripts.m100_p34_source_replay_gate import run_p34_full_source_replay
            step = run_p34_full_source_replay(
                root, data_root=source_data, output=source_output,
                reference_p22=p31_reference_p22)
        report["steps"].append(step)
        report["p31_full_original_source_replay"] = {
            "requested": True,
            "status": (step.get("child_status")
                       if step["returncode"] == 0 else
                       step.get("reason", "p34_source_replay_failed")),
            "returncode": step["returncode"],
            "report_path": str(source_output),
            "original_gzip_bodies_verified": step.get("verified_archive_bodies", 0),
            "original_xg_rows_verified": step.get("verified_original_rows", 0),
            "same_fixture_replayed": step.get("verified_same_fixture_cases", 0),
            "production_ready": False,
            "selection_recommendation": "NO_CALL",
        }
    report["all_checks_passed"] = all(x["returncode"] == 0 for x in report["steps"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return 0 if report["all_checks_passed"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=Path("offline_acceptance_report.json"))
    parser.add_argument("--p31-full-replay", action="store_true",
                        help="also run real full 45-gzip/14,635-row/3,657-case P3.1 Python replay")
    parser.add_argument("--p31-output", type=Path, default=None,
                        help="fresh report file for P3.1 source replay; never overwrites")
    parser.add_argument("--p31-data-root", type=Path, default=None,
                        help="directory containing the actual 45 archived gzip source bodies")
    parser.add_argument("--p31-reference-p22", type=Path, default=None,
                        help="optional original P2.2 immutable V8 mirror reference")
    parser.add_argument("--p41-forward-evidence", action="store_true",
                        help="audit complete original 50-match forward registry and 34/15 saved evidence; not production authorization")
    parser.add_argument("--p41-output", type=Path, default=None,
                        help="fresh P4.1 original forward cohort metadata audit report")
    args = parser.parse_args(argv)
    return run_acceptance(
        args.root, output=args.output.resolve(),
        p31_full_replay=args.p31_full_replay,
        p31_output=args.p31_output,
        p31_data_root=args.p31_data_root,
        p31_reference_p22=args.p31_reference_p22,
        p41_forward_evidence=args.p41_forward_evidence,
        p41_output=args.p41_output)


if __name__ == "__main__":
    raise SystemExit(main())
