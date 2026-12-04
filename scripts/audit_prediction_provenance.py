#!/usr/bin/env python3
"""Audit immutable pre-match prediction evidence before M99 holdout evaluation.

A missing snapshot is a visible blocker, not a successful validation. This audit
checks metadata and probability records; it cannot independently prove that an
operator did not falsify timestamps, so signed/externally timestamped evidence
is still required for a production claim.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches"
PREDICTIONS = DATA / "frozen_m99_predictions_2025_26.jsonl"
MANIFEST = DATA / "frozen_m99_prediction_manifest.json"
OUTPUT = DATA / "prediction_provenance_audit.json"


def parse_time(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def audit(prediction_bytes: bytes | None, manifest: object, input_snapshot_bytes: bytes | None = None) -> dict:
    blockers = []
    warnings = [
        "Self-reported timestamps and hashes are integrity checks, not independent trusted timestamping or proof against deliberate falsification."
    ]
    if prediction_bytes is None:
        blockers.append("frozen full-M99 prediction JSONL is missing")
        raw_rows = []
    else:
        raw_rows = []
        try:
            decoded_lines = prediction_bytes.decode("utf-8").splitlines()
        except UnicodeDecodeError:
            decoded_lines = []
            blockers.append("frozen prediction JSONL is not valid UTF-8")
        for line_no, line in enumerate(decoded_lines, start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                blockers.append(f"invalid JSON at prediction line {line_no}")
                continue
            if not isinstance(value, dict):
                blockers.append(f"prediction line {line_no} is not an object")
                continue
            raw_rows.append(value)

    if not isinstance(manifest, dict):
        manifest = {}
        blockers.append("frozen prediction manifest is missing or invalid")

    if manifest.get("model_scope") != "full_m99_engine":
        blockers.append("manifest model_scope must be full_m99_engine")
    if re.fullmatch(r"[0-9a-fA-F]{40}", str(manifest.get("model_commit_sha", ""))) is None:
        blockers.append("manifest must pin a 40-character model_commit_sha")
    if manifest.get("predictions_frozen_before_results") is not True:
        blockers.append("manifest does not attest predictions frozen before results")
    # The prediction hash alone only freezes outputs. Require a separately
    # pinned input-snapshot digest so the evidence can later be tied to the
    # exact pre-match features used by the engine.
    input_digest = manifest.get("input_snapshot_sha256")
    if not isinstance(input_digest, str) or re.fullmatch(r"[0-9a-fA-F]{64}", input_digest) is None:
        blockers.append("manifest input_snapshot_sha256 must pin the exact pre-match input snapshot")
    elif input_snapshot_bytes is None:
        blockers.append("pre-match input snapshot file is missing")
    elif hashlib.sha256(input_snapshot_bytes).hexdigest().lower() != input_digest.lower():
        blockers.append("input snapshot SHA-256 does not match manifest")
    input_name = manifest.get("input_snapshot_file")
    if not isinstance(input_name, str) or not input_name.strip() or Path(input_name).name != input_name:
        blockers.append("manifest input_snapshot_file must be a safe filename within data/matches")
    frozen_at = parse_time(manifest.get("frozen_at_utc"))
    if frozen_at is None:
        blockers.append("manifest frozen_at_utc must be an ISO-8601 timestamp with timezone")
    if prediction_bytes is not None:
        actual_digest = hashlib.sha256(prediction_bytes).hexdigest()
        expected_digest = manifest.get("predictions_sha256")
        if not isinstance(expected_digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_digest):
            blockers.append("manifest predictions_sha256 must be a 64-character SHA-256")
        elif actual_digest.lower() != expected_digest.lower():
            blockers.append("prediction JSONL SHA-256 does not match manifest")
    expected_count = manifest.get("prediction_count")
    if not isinstance(expected_count, int) or isinstance(expected_count, bool) or expected_count <= 0:
        blockers.append("manifest prediction_count must be a positive integer")
    elif expected_count != len(raw_rows):
        blockers.append(f"prediction count mismatch: manifest={expected_count}, rows={len(raw_rows)}")

    seen = set()
    invalid_rows = 0
    for line_no, row in enumerate(raw_rows, start=1):
        match_id = row.get("match_id")
        if not isinstance(match_id, str) or not match_id.strip() or match_id in seen:
            blockers.append(f"missing or duplicate match_id at prediction row {line_no}")
        else:
            seen.add(match_id)
        kickoff = parse_time(row.get("kickoff_utc"))
        predicted = parse_time(row.get("predicted_at_utc"))
        if kickoff is None or predicted is None:
            blockers.append(f"invalid kickoff_utc/predicted_at_utc at prediction row {line_no}")
        else:
            if predicted >= kickoff:
                blockers.append(f"prediction timestamp is not before kickoff at row {line_no}")
            if frozen_at is not None and predicted > frozen_at:
                blockers.append(f"prediction timestamp occurs after manifest freeze time at row {line_no}")
            if frozen_at is not None and frozen_at >= kickoff:
                blockers.append(f"manifest freeze time is not before kickoff at row {line_no}")
        probs = row.get("probabilities")
        if not isinstance(probs, dict):
            blockers.append(f"probabilities object missing at prediction row {line_no}")
            invalid_rows += 1
            continue
        if set(probs) != {"H", "D", "A"}:
            blockers.append(f"probabilities must contain exactly H, D, A at prediction row {line_no}")
            invalid_rows += 1
            continue
        values = [probs.get(k) for k in ("H", "D", "A")]
        if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or not 0 <= v <= 1 for v in values):
            blockers.append(f"invalid H/D/A probability at prediction row {line_no}")
            invalid_rows += 1
        elif abs(sum(values) - 1.0) > 1e-6:
            blockers.append(f"H/D/A probabilities do not sum to 1 at prediction row {line_no}")
            invalid_rows += 1
        if any(k in row for k in ("actual", "home_goals", "away_goals", "result")):
            blockers.append(f"outcome field present in frozen prediction row {line_no}")

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "PREDICTION_PROVENANCE_AUDIT_BLOCKED" if blockers else "PREDICTION_PROVENANCE_STRUCTURE_PASS_WITH_TRUST_LIMITATION",
        "prediction_rows": len(raw_rows),
        "invalid_probability_rows": invalid_rows,
        "prediction_sha256": hashlib.sha256(prediction_bytes).hexdigest() if prediction_bytes is not None else None,
        "blockers": sorted(set(blockers)),
        "warnings": warnings,
        "interpretation": "A structural provenance pass does not validate predictive quality, data correctness, or production readiness. Trusted external timestamping/signatures and verified pre-match input snapshots remain necessary.",
    }


def main() -> int:
    payload = PREDICTIONS.read_bytes() if PREDICTIONS.exists() else None
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else None
    except (OSError, json.JSONDecodeError):
        manifest = None
    input_snapshot = None
    if isinstance(manifest, dict):
        input_name = manifest.get("input_snapshot_file")
        if isinstance(input_name, str) and input_name.strip() and Path(input_name).name == input_name:
            snapshot_path = DATA / input_name
            if snapshot_path.is_file():
                input_snapshot = snapshot_path.read_bytes()
    report = audit(payload, manifest, input_snapshot)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "prediction_rows", "invalid_probability_rows", "blockers", "warnings")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
