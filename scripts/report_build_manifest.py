"""Record and verify the exact local inputs, source code and report bytes."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INPUTS = (
    "data/matches/openfootball_2018_2025.jsonl",
    "data/matches/historical_odds_2018_2026.jsonl",
    "data/matches/historical_odds_manifest.json",
    "data/matches/understat_xg_2018_2026.jsonl",
    "data/teams.json", "data/league_params.json",
)
REPORTS = tuple("data/matches/" + name + ".json" for name in (
    "quality_audit", "season_coverage_audit", "team_alias_candidates",
    "feature_availability_audit", "score_only_baseline_backtest",
    "team_poisson_backtest", "baseline_comparison_calibration",
    "independent_holdout_2025_26", "holdout_paired_uncertainty",
    "market_odds_backtest", "over_under_market_backtest",
    "asian_handicap_market_backtest", "historical_odds_quality_audit",
    "odds_snapshot_movement_audit", "prediction_provenance_audit", "release_gate_audit",
))


def hashes(root, paths):
    result = {}
    for relative in paths:
        path = root / relative
        if not path.is_file():
            raise ValueError(f"Missing build file: {relative}")
        result[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def build_manifest(root: Path, revision: str) -> dict:
    excluded = {"tests", "__pycache__", ".git", ".venv", "venv", "work", "outputs"}
    source_paths = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.py")
                          if not excluded.intersection(p.relative_to(root).parts))
    if not source_paths:
        raise ValueError("No Python source files in build")
    # Include every tracked-style data config/manifest, not generated reports.
    # These influence joins, result corrections, coverage and backtest behavior.
    auxiliary = {p.relative_to(root).as_posix() for p in (root / "data").rglob("*.json")
                 if p.relative_to(root).as_posix() not in REPORTS
                 and p.name != "report_build_manifest.json"}
    auxiliary.update(p.relative_to(root).as_posix() for p in (root / "data").rglob("*.jsonl"))
    if (root / "requirements.txt").exists():
        auxiliary.add("requirements.txt")
    inputs = sorted(set(INPUTS) | auxiliary)
    for relative in REPORTS:
        path = root / relative
        if not path.is_file():
            raise ValueError(f"Missing build file: {relative}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Invalid report JSON: {relative}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"Report is not an object: {relative}")
    return {"schema_version": 1, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "code_revision": revision, "input_sha256": hashes(root, inputs),
            "source_sha256": hashes(root, source_paths), "report_sha256": hashes(root, REPORTS),
            "interpretation": "Byte-level build provenance only; not temporal authenticity, model validation or production approval."}


def verify_manifest(root: Path, recorded: dict) -> list[str]:
    if not isinstance(recorded, dict) or recorded.get("schema_version") != 1:
        return ["unsupported_or_invalid_build_manifest"]
    try:
        actual = build_manifest(root, recorded.get("code_revision", ""))
    except (OSError, ValueError) as exc:
        return [str(exc)]
    return [key + "_mismatch" for key in ("input_sha256", "source_sha256", "report_sha256")
            if recorded.get(key) != actual[key]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = ROOT / "data/matches/report_build_manifest.json"
    try:
        if args.check:
            errors = verify_manifest(ROOT, json.loads(output.read_text(encoding="utf-8")))
            print(json.dumps({"status": "MISMATCH" if errors else "MATCH", "errors": errors}))
            return 1 if errors else 0
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        report = build_manifest(ROOT, revision)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "BUILD_MANIFEST_CREATED", "code_revision": revision}))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "BUILD_MANIFEST_ERROR", "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
