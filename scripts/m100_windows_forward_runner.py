"""Windows/standalone M100 prospective evidence runner, no GitHub Actions quota.

Acquires actual *future* ESPN fixture bytes, independently audits local bytes,
retains research-only market/injury evidence and freezes measured-xG forecasts.
Every run writes a new immutable-name directory. No results are fabricated and
nothing promotes M100 to production. A failed stage remains an explicit gap.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
HEX_SHA = re.compile(r"[a-f0-9]{40}\Z")


def _read(path):
    return json.loads(Path(path).read_bytes())


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def _exec(argv, *, cwd):
    return subprocess.run([sys.executable, *map(str, argv)], cwd=cwd,
                          capture_output=True, text=True, timeout=1800, check=False)


def _stage(stages, name, args, expected, *, cwd, runner):
    try:
        reply = runner(args, cwd=cwd)
        rc, stdout, stderr = reply.returncode, reply.stdout, reply.stderr
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError) as exc:
        rc, stdout, stderr = 127, "", str(exc)
    path = Path(expected) if expected is not None else None
    good = rc == 0 and path is not None and path.is_file()
    entry = {
        "status": "OUTPUT_PRESENT_NEEDS_CROSS_CHECK" if good else "FAILED_OR_MISSING_OUTPUT",
        "returncode": rc,
        "stdout_tail": str(stdout)[-2000:],
        "stderr_tail": str(stderr)[-2000:],
        "output": str(path) if path is not None else None,
        "output_sha256": _hash(path) if good else None,
    }
    stages[name] = entry
    return good


def _valid_sha(value):
    return isinstance(value, str) and HEX_SHA.fullmatch(value) is not None


def _bound_to_fixture_source(path, expected_index_sha, field):
    try:
        return _read(path).get(field) == expected_index_sha
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _git_head(cwd):
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd,
                            capture_output=True, text=True, timeout=10, check=False)
    value = result.stdout.strip().lower()
    return value if result.returncode == 0 and _valid_sha(value) else None


def run_capture(output_root, *, repository=REPO, manifest=None, history=None,
                model_commit_sha=None, horizon_hours=48,
                capture_leagues=None, schedule_leagues=None,
                schedule_window_days=7, previous_market=None,
                runner=_exec, git_head_fn=_git_head,
                now_fn=lambda: datetime.now(timezone.utc)):
    """Return a local audit report; partial attempts retain original bytes.

    runner accepts (script argument list, cwd=Path) -> CompletedProcess-like.
    This is injectable for offline tests, so no network is needed for QA.
    """
    repository = Path(repository).resolve()
    root = Path(output_root).resolve()
    if (root.exists() or type(horizon_hours) is not int or not 1 <= horizon_hours <= 72
            or type(schedule_window_days) is not int
            or not 1 <= schedule_window_days <= 21):
        raise ValueError("new unique output root, 1..72h horizon and 1..21d schedule window required")
    started = now_fn()
    if not isinstance(started, datetime) or started.tzinfo is None:
        raise ValueError("timezone-aware clock required")
    first = root / "fixture_sources"
    if capture_leagues is None:
        capture_leagues = ("eng.1", "eng.2", "ger.1", "esp.1", "ita.1",
                           "fra.1", "por.1", "ned.1", "aus.1")
    if (not isinstance(capture_leagues, (tuple, list)) or not capture_leagues
            or any(not isinstance(v, str) or not re.fullmatch(r"[a-z]{3}\.[0-9]+", v)
                   for v in capture_leagues)
            or len(set(capture_leagues)) != len(capture_leagues)):
        raise ValueError("invalid capture_leagues")
    if schedule_leagues is not None and (
            not isinstance(schedule_leagues, (tuple, list))
            or not schedule_leagues or len(set(schedule_leagues)) != len(schedule_leagues)
            or any(not isinstance(v, str) or not re.fullmatch(r"[a-zA-Z0-9.]{2,40}", v)
                   for v in schedule_leagues)):
        raise ValueError("invalid optional schedule leagues")
    root.mkdir(parents=True)
    scripts = repository / "scripts"
    stages, blockers = {}, []
    succeeded, halted, frozen_count = False, False, 0
    fixture_index = first / "forward_index.json"
    raw_audit = first / "fixture_raw_provenance_audit.json"
    ledger = first / "market_observation_ledger.json"
    movement = first / "market_observation_movement_audit.json"
    injury = first / "injury_capture_summary.json"
    frozen = root / "research_freezes" / "frozen_research_index.json"
    try:
        args = [scripts / "m100_forward_fixture_capture.py", "--output-dir", first,
                "--horizon-hours", str(horizon_hours),
                "--leagues", *capture_leagues]
        if not _stage(stages, "fixtures", args, fixture_index,
                      cwd=repository, runner=runner):
            blockers.append("future_fixture_acquisition_failed")
            halted = True
        if not halted:
            if not _stage(stages, "original_bytes", [
                scripts / "audit_forward_fixture_source_bytes.py",
                "--root", first, "--output", raw_audit],
                raw_audit, cwd=repository, runner=runner):
                blockers.append("original_fixture_raw_bytes_audit_failed")
                halted = True
            else:
                raw_evidence = _read(raw_audit)
                if (raw_evidence.get("status")
                        != "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED"
                        or raw_evidence.get("source_index_sha256") != _hash(fixture_index)
                        or raw_evidence.get("issues")):
                    blockers.append("original_fixture_byte_audit_not_source_bound")
                    halted = True
        if not halted:
            previous = (Path(previous_market) if previous_market is not None
                        else repository / "data/matches/m100_forward_market_observation_ledger.json")
            args = [scripts / "m100_forward_market_ledger.py",
                    "--root", first, "--output", ledger]
            if previous.is_file():
                args += ["--previous", previous]
            if (_stage(stages, "market_observation", args, ledger,
                       cwd=repository, runner=runner)
                    and _bound_to_fixture_source(
                        ledger, _hash(fixture_index), "current_forward_index_sha256")):
                if not _stage(stages, "local_market_movement", [
                    scripts / "m100_forward_market_movement_audit.py",
                    "--ledger", ledger, "--output", movement],
                    movement, cwd=repository, runner=runner):
                    blockers.append("local_market_movement_audit_failed")
            else:
                blockers.append("market_observation_missing_not_imputed")
            if not (_stage(stages, "injury_source_optional", [
                    scripts / "m100_forward_injury_capture.py",
                    "--root", first, "--captures", first / "injury_captures",
                    "--output", injury],
                    injury, cwd=repository, runner=runner)
                    and _bound_to_fixture_source(
                        injury, _hash(fixture_index), "forward_fixture_index_sha256")):
                blockers.append("injury_source_missing_skipped_no_lineups")
            if model_commit_sha is None:
                model_commit_sha = git_head_fn(repository)
            if not _valid_sha(model_commit_sha):
                blockers.append("no_real_repository_commit_sha_for_research_freeze")
            else:
                manifest = Path(manifest) if manifest is not None else (
                    repository / "data/matches/understat_xg_manifest.json")
                history = Path(history) if history is not None else (
                    repository / "data/matches/understat_xg_2018_2026.jsonl")
                if not (manifest.is_file() and history.is_file()):
                    blockers.append("missing_real_measured_xg_archive_or_manifest")
                else:
                    if _stage(stages, "research_freeze", [
                        scripts / "m100_forward_research_freeze.py",
                        "--fixtures", fixture_index, "--manifest", manifest,
                        "--history", history,
                        "--model-commit-sha", model_commit_sha,
                        "--output-dir", root / "research_freezes"],
                        frozen, cwd=repository, runner=runner):
                        report = _read(frozen)
                        if (report.get("production_ready") is not False
                                or report.get("fixture_index_sha256") != _hash(fixture_index)
                                or report.get("status") != "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION"):
                            blockers.append("freeze_index_identity_or_research_status_invalid")
                        else:
                            frozen_count = report.get("frozen_research_forecasts", 0)
                            if type(frozen_count) is not int or frozen_count < 0:
                                blockers.append("invalid_research_freeze_forecast_count")
                            else:
                                succeeded = True
                    else:
                        blockers.append("historical_xg_research_freeze_failed")
            if schedule_leagues is not None:
                if not _stage(stages, "schedule_optional", [
                    scripts / "m100_batch_schedule_capture.py",
                    "--fixture-index", fixture_index,
                    *[token for league in schedule_leagues
                      for token in ("--league", league)],
                    "--window-days", str(schedule_window_days),
                    "--capture-root", root / "schedule_captures",
                    "--output", root / "schedule_batch.json"],
                    root / "schedule_batch.json", cwd=repository, runner=runner):
                    blockers.append("requested_schedule_capture_unavailable_not_imputed")
        if succeeded and ledger.is_file() and injury.is_file():
            temp = root / "same_batch_audit_inputs"
            temp.mkdir()
            links = {
                "m100_forward_fixture_index.json": fixture_index,
                "m100_forward_frozen_research_index.json": frozen,
                "m100_forward_market_observation_ledger.json": ledger,
                "m100_forward_injury_capture_summary.json": injury,
                "m100_forward_fixture_raw_audit.json": raw_audit,
            }
            for name, source in links.items():
                shutil.copyfile(source, temp / name)
            cutoff = now_fn()
            if not isinstance(cutoff, datetime) or cutoff.tzinfo is None:
                raise ValueError("invalid final audit timestamp")
            if not _stage(stages, "same_batch_source_coverage", [
                scripts / "m100_source_coverage_audit.py",
                "--data-root", temp,
                "--as-of", cutoff.isoformat(),
                "--output", root / "same_batch_source_coverage.json"],
                root / "same_batch_source_coverage.json",
                cwd=repository, runner=runner):
                blockers.append("same_batch_source_coverage_audit_failed")
            elif _read(root / "same_batch_source_coverage.json").get("blockers"):
                blockers.append("same_batch_source_coverage_contains_blockers")
        elif succeeded:
            blockers.append("same_batch_coverage_unavailable_due_to_optional_source_gaps")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        blockers.append("unhandled_pipeline_audit_error:" + type(exc).__name__ + ":" + str(exc)[:120])
    finish = now_fn()
    result = {
        "status": ("RESEARCH_EVIDENCE_PIPELINE_BLOCKED" if not succeeded
                   else "RESEARCH_ARCHIVE_WITH_ZERO_ELIGIBLE_FORECASTS"
                   if frozen_count == 0
                   else "RESEARCH_FREEZE_ARCHIVED_WITH_SOURCE_GAPS" if blockers
                   else "RESEARCH_FREEZE_ARCHIVED_NOT_PRODUCTION"),
        "started_at_utc": started.isoformat(),
        "finished_at_utc": finish.isoformat() if isinstance(finish, datetime) else None,
        "research_model_commit_sha_declared": model_commit_sha if _valid_sha(model_commit_sha) else None,
        "research_forecasts_frozen": frozen_count if succeeded else None,
        "stages": stages, "blockers": blockers,
        "original_source_bytes_stored_locally": (
            stages.get("original_bytes", {}).get("status") == "OUTPUT_PRESENT_NEEDS_CROSS_CHECK"
            and bool(list((first / "captures").glob("*/response.bin")))),
        "source_capture_directory_created": first.exists(),
        "starting_lineups_required": False,
        "publisher_timestamps_independently_authenticated": False,
        "betting_recommendations_issued": False,
        "prediction_accuracy_validated": False,
        "production_ready": False,
    }
    _write_new(root / "local_pipeline_result.json", result)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output-root", required=True, type=Path)
    p.add_argument("--repository", default=REPO, type=Path)
    p.add_argument("--horizon-hours", default=48, type=int)
    p.add_argument("--model-commit-sha")
    p.add_argument("--schedule-league", action="append", dest="schedule_leagues")
    p.add_argument("--schedule-window-days", type=int, default=7)
    args = p.parse_args(argv)
    try:
        result = run_capture(
            args.output_root, repository=args.repository,
            horizon_hours=args.horizon_hours, model_commit_sha=args.model_commit_sha,
            schedule_leagues=args.schedule_leagues,
            schedule_window_days=args.schedule_window_days)
    except (OSError, ValueError, TypeError) as exc:
        print("M100_LOCAL_EVIDENCE_RUN_REJECTED:" + str(exc)[:200], file=sys.stderr)
        return 2
    print(json.dumps({k: result[k] for k in
                      ("status", "started_at_utc", "finished_at_utc",
                       "blockers", "production_ready")},
                     ensure_ascii=False, indent=2))
    return 0 if result["status"] == "RESEARCH_FREEZE_ARCHIVED_NOT_PRODUCTION" else 1


if __name__ == "__main__":
    raise SystemExit(main())
