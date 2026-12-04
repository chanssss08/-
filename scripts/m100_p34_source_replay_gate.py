"""P3.4 offline-only gate for an actual P3.1 full original-source Python replay.

No GitHub Actions. No fake success when source files are missing, the Python
process fails or the child JSON only advertises a status without real counts.
This gate verifies report structure, not historical source availability at the
original pre-match timestamps; it never authorizes production predictions.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

ACCEPTED = "P31_VERIFIED_45_BODY_GOAL_SHAPE_FOURCLASS_REPLAY_RESEARCH_ONLY"
CANDIDATES = ["baseline", "goals_only", "goals_xg_blend_50"]


def verify_p31_receipt(payload):
    """Do not trust subprocess success, a status label or loose truthy flags."""
    if not isinstance(payload, dict):
        return False, "p34_receipt_not_json_object"
    if payload.get("status") != ACCEPTED:
        return False, "p34_p31_full_replay_not_accepted"
    if (type(payload.get("original_gzip_bodies_verified")) is not int or
            payload["original_gzip_bodies_verified"] != 45 or
            type(payload.get("original_xg_rows_verified")) is not int or
            payload["original_xg_rows_verified"] != 14635 or
            type(payload.get("same_fixture_original_cases")) is not int or
            payload["same_fixture_original_cases"] != 3657):
        return False, "p34_full_archive_source_or_case_counts_mismatch"
    if (payload.get("same_source_original_1x2_and_five_markets_crosschecked") is not True or
            payload.get("same_matrix_over_and_btts_graded_against_original_p29") is not True or
            payload.get("new_weights_fitted_from_eight_game_postmatch_review") is not False or
            payload.get("authenticated_original_publisher_prematch_availability") is not False or
            payload.get("official_live_model_modified") is not False or
            payload.get("production_ready") is not False or
            payload.get("selection_recommendation") != "NO_CALL" or
            payload.get("three_predeclared_candidates") != CANDIDATES):
        return False, "p34_p31_source_or_production_safety_claim_mismatch"
    cases = payload.get("fourclass_over_under_btts_and_unilateral_tail_scores")
    if not isinstance(cases, dict) or set(cases) != set(CANDIDATES):
        return False, "p34_three_candidate_reliability_scorecards_missing"
    for item in cases.values():
        if not isinstance(item, dict):
            return False, "p34_three_candidate_reliability_scorecards_missing"
        periods = item.get("by_period")
        if not isinstance(periods, dict) or set(periods) != {
                "2024_25", "2025_26", "2026_27_partial"}:
            return False, "p34_original_chronological_period_scorecards_missing"
        pooled = item.get("pooled")
        if not isinstance(pooled, dict) or type(pooled.get("fixtures")) is not int or pooled["fixtures"] != 3657:
            return False, "p34_original_pooled_case_count_mismatch"
        for name in ("2024_25", "2025_26", "2026_27_partial"):
            block = item["by_period"][name]
            count = {"2024_25": 1673, "2025_26": 1693,
                     "2026_27_partial": 291}[name]
            if not isinstance(block, dict) or block.get("fixtures") != count:
                return False, "p34_original_period_case_count_mismatch"
    # P3.6: a status and plausible 45/14635/3657 counts alone are insufficient.
    # Reject receipt files with fake nested scorecards or contradictory labels.
    from scripts.m100_p36_receipt_integrity import verify_p31_deep_receipt
    detail_ok, detail_reason = verify_p31_deep_receipt(payload, CANDIDATES)
    if not detail_ok:
        return False, detail_reason
    return True, "p34_p31_original_source_replay_and_scorecards_checked"


def run_p34_full_source_replay(root: Path, *, data_root: Path, output: Path,
                               reference_p22: Path | None = None) -> dict:
    """Attempt the real replay once, then grade the actual child report."""
    root = Path(root).resolve()
    data_root = Path(data_root).resolve()
    output = Path(output).resolve()
    name = "p31_full_original_source_fourclass_replay"
    fixed = {"name": name, "report_path": str(output),
             "production_ready": False, "selection_recommendation": "NO_CALL"}
    if output.exists():
        return {**fixed, "returncode": 2,
                "reason": "p34_refuses_to_overwrite_existing_source_replay"}
    if not (root / "scripts/m100_p31_full_archive_goal_shape_replay.py").is_file():
        return {**fixed, "returncode": 1,
                "reason": "p34_original_p31_python_runner_missing"}
    if not data_root.is_dir():
        return {**fixed, "returncode": 1,
                "reason": "p34_original_archive_data_directory_missing"}
    command = [sys.executable,
               str(root / "scripts/m100_p31_full_archive_goal_shape_replay.py"),
               "--data-root", str(data_root), "--output", str(output)]
    if reference_p22 is not None:
        command.extend(["--reference-p22", str(Path(reference_p22).resolve())])
    try:
        proc = subprocess.run(command, cwd=root, text=True, capture_output=True,
                              encoding="utf-8", errors="replace", check=False,
                              timeout=7200)
    except subprocess.TimeoutExpired:
        return {**fixed, "returncode": 1,
                "reason": "p34_original_full_source_python_replay_timeout"}
    except OSError as exc:
        return {**fixed, "returncode": 1,
                "reason": "p34_replay_python_process_unavailable:" + type(exc).__name__}
    try:
        if not output.is_file():
            return {**fixed, "returncode": 1,
                    "reason": "p34_original_source_replay_report_not_created",
                    "process_returncode": proc.returncode}
        payload = json.loads(output.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, OSError):
        return {**fixed, "returncode": 1,
                "reason": "p34_invalid_original_source_replay_json",
                "process_returncode": proc.returncode}
    ok, reason = verify_p31_receipt(payload)
    if proc.returncode != 0:
        ok = False
        reason = "p34_original_source_replay_process_failed"
    return {**fixed, "returncode": 0 if ok else 1,
            "process_returncode": proc.returncode, "reason": reason,
            "child_status": payload.get("status") if isinstance(payload, dict) else None,
            "stdout_tail": proc.stdout[-3000:], "stderr_tail": proc.stderr[-3000:],
            "verified_archive_bodies": 45 if ok else 0,
            "verified_original_rows": 14635 if ok else 0,
            "verified_same_fixture_cases": 3657 if ok else 0}
