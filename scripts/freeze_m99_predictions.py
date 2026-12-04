#!/usr/bin/env python3
"""Freeze a real pre-match M99 prediction export and its exact input snapshot.

This utility never generates predictions. It accepts predictions produced by the
actual engine, validates them, hashes the bytes, and writes a manifest only when
the evidence is structurally valid. Freeze the artifacts before any kickoff.
"""
from __future__ import annotations
import argparse, hashlib, json, re, sys, subprocess
from pathlib import Path
try:
    from .audit_prediction_provenance import audit, parse_time
except ImportError:
    from audit_prediction_provenance import audit, parse_time

def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()

def verify_model_commit_is_current(requested: str, current: str) -> None:
    """Reject a manifest that pins a valid-looking but unrelated source revision."""
    if not re.fullmatch(r"[0-9a-fA-F]{40}", str(current or "")):
        raise ValueError("cannot determine current checked-out Git commit")
    if not re.fullmatch(r"[0-9a-fA-F]{40}", str(requested or "")):
        raise ValueError("model commit must be a full 40-character Git SHA")
    if requested.lower() != current.lower():
        raise ValueError("model commit does not match the checked-out engine revision")

def freeze(predictions: bytes, snapshot: bytes, snapshot_name: str, model_commit: str, frozen_at: str) -> dict:
    if not snapshot.strip():
        raise ValueError("pre-match input snapshot must not be empty")
    try:
        snapshot_value = json.loads(snapshot.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("pre-match input snapshot must be valid UTF-8 JSON") from exc
    if not isinstance(snapshot_value, (dict, list)) or not snapshot_value:
        raise ValueError("pre-match input snapshot must be a non-empty JSON object or array")
    if not re.fullmatch(r"[0-9a-fA-F]{40}", model_commit):
        raise ValueError("model commit must be a full 40-character Git SHA")
    if not snapshot_name or Path(snapshot_name).name != snapshot_name:
        raise ValueError("snapshot name must be a safe filename without directories")
    frozen = parse_time(frozen_at)
    if frozen is None:
        raise ValueError("frozen_at must be an ISO-8601 timestamp with timezone")
    try:
        rows = [json.loads(line) for line in predictions.decode("utf-8").splitlines() if line.strip()]
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"prediction input is not valid UTF-8 JSONL: {exc}") from exc
    if not rows:
        raise ValueError("prediction input contains no rows")
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"row {i} must be a JSON object")
        kickoff, predicted = parse_time(row.get("kickoff_utc")), parse_time(row.get("predicted_at_utc"))
        if kickoff is None or predicted is None:
            raise ValueError(f"row {i} needs timezone-aware kickoff_utc and predicted_at_utc")
        if predicted >= kickoff or frozen >= kickoff or predicted > frozen:
            raise ValueError(f"row {i} is not demonstrably frozen before kickoff")
        if any(k in row for k in ("actual", "home_goals", "away_goals", "result")):
            raise ValueError(f"row {i} contains outcome leakage")
    manifest = {
        "model_scope": "full_m99_engine", "model_commit_sha": model_commit.lower(),
        "predictions_frozen_before_results": True, "input_snapshot_file": snapshot_name,
        "input_snapshot_sha256": sha256(snapshot), "frozen_at_utc": frozen.isoformat().replace("+00:00", "Z"),
        "predictions_sha256": sha256(predictions), "prediction_count": len(rows),
        "freeze_method": "scripts/freeze_m99_predictions.py",
        "trust_note": "Hashes establish byte identity, not independent trusted timestamping or proof against deliberate falsification."
    }
    report = audit(predictions, manifest, snapshot)
    if report["blockers"]:
        raise ValueError("provenance audit blocked: " + "; ".join(report["blockers"]))
    return manifest

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", required=True, help="Actual engine prediction JSONL, with no outcomes")
    parser.add_argument("--input-snapshot", required=True, help="Exact pre-match inputs used by the engine")
    parser.add_argument("--model-commit", required=True, help="Full 40-character Git SHA for the engine revision")
    parser.add_argument("--frozen-at", required=True, help="Timezone-aware ISO-8601 timestamp before every kickoff")
    parser.add_argument("--manifest-out", required=True, help="Destination JSON manifest")
    args = parser.parse_args()
    prediction_path, snapshot_path = Path(args.predictions), Path(args.input_snapshot)
    if not prediction_path.is_file() or not snapshot_path.is_file():
        parser.error("prediction export and input snapshot must both exist as files")
    try:
        current_commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        verify_model_commit_is_current(args.model_commit, current_commit)
        manifest = freeze(prediction_path.read_bytes(), snapshot_path.read_bytes(), snapshot_path.name, args.model_commit, args.frozen_at)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"FREEZE_BLOCKED: {exc}", file=sys.stderr)
        return 2
    output = Path(args.manifest_out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "FROZEN_EVIDENCE_STRUCTURALLY_VALID", "prediction_count": manifest["prediction_count"],
        "predictions_sha256": manifest["predictions_sha256"], "input_snapshot_sha256": manifest["input_snapshot_sha256"],
        "manifest": str(output)}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
