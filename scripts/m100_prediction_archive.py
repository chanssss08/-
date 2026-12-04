"""Create and verify M100 research freezes; local timestamps are not attestation."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from decimal import Decimal
import re
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
from m100_engine import analyze
from model import VERSION
from market_validation.common import _instant
from scripts.m100_source_bundle import build_bundle, verify_bundle, FORMAT as BUNDLE_FORMAT

SCOPE = "m100_historical_xg_research"
FILES = ("input.json", "prediction.json")
CAPSULE = "source_code.zip"
V2_FILES = FILES + (CAPSULE,)


def now():
    return datetime.now(timezone.utc).isoformat()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def source_hashes():
    # Include numerical dependencies and adapters; exclude evaluation artifacts.
    excluded = {"tests", "work", "outputs", ".git", ".venv", "venv", "__pycache__"}
    return {p.relative_to(ROOT).as_posix(): digest(p.read_bytes())
            for p in sorted(ROOT.rglob("*.py"))
            if not excluded.intersection(p.relative_to(ROOT).parts)}


def _validate_new_frozen_research_probabilities(prediction):
    """New archives must encode an exact unit-mass, strictly pre-match 1X2.

    Historical archives are never rewritten; this check applies only while
    creating *future* original freezes, before any files are published.
    """
    if not isinstance(prediction, dict) or prediction.get("production_ready") is not False:
        raise ValueError("invalid_new_frozen_prediction_status")
    research = prediction.get("research_forecast")
    if not isinstance(research, dict) or research.get("status") != "RESEARCH_FORECAST":
        raise ValueError("missing_new_research_forecast")
    probs = research.get("probabilities")
    structure = research.get("structural")
    if (not isinstance(probs, dict) or set(probs) != {"H", "D", "A"}
            or not isinstance(structure, dict)
            or structure.get("probabilities") != probs):
        raise ValueError("new_frozen_1x2_disagrees_with_original_structure")
    if any(type(probs[k]) not in (float, int)
           or not math.isfinite(probs[k]) or not 0 <= probs[k] <= 1
           for k in ("H", "D", "A")):
        raise ValueError("new_frozen_1x2_has_invalid_probability")
    if sum((Decimal(str(probs[k])) for k in ("H", "D", "A")), Decimal(0)) != Decimal(1):
        raise ValueError("new_frozen_1x2_requires_exact_unit_mass")


def freeze(envelope, output_root, *, model_commit_sha):
    """Use actual local execution time, never a caller-supplied historical time."""
    if not isinstance(model_commit_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", model_commit_sha):
        raise ValueError("model_commit_sha must be a 40-character lowercase commit declaration")
    if not isinstance(envelope, dict) or "match" in envelope:
        raise ValueError("M100 target/history envelope required")
    data = json.loads(encoded(envelope))
    started = now()
    supplied = data.get("analysis_at_utc")
    if supplied is not None:
        raise ValueError("freeze sets analysis_at_utc from execution time; omit it from input")
    data["analysis_at_utc"] = started
    before = source_hashes()
    prediction = analyze(data)
    _validate_new_frozen_research_probabilities(prediction)
    if before != source_hashes():
        raise ValueError("source files changed during calculation")
    # Preserve exact source bytes so future module upgrades do not destroy the
    # ability to audit frozen research forecasts made under older code.
    # The bundle is NEVER executed; cross-version recomputation remains pending.
    source_capsule = build_bundle(ROOT, before)
    if before != source_hashes():
        raise ValueError("source files changed during frozen bundle creation")
    finished = now()
    kickoff = _instant(data.get("target", {}).get("kickoff_utc"))
    if (kickoff is None or _instant(finished) >= kickoff or _instant(finished) < _instant(started)
            or prediction.get("status") != "RESEARCH_ANALYZED"):
        raise ValueError("freeze requires a successful research calculation completed before kickoff")
    payloads = {"input.json": encoded(data), "prediction.json": encoded(prediction),
                CAPSULE: source_capsule}
    manifest = {
        "schema_version": 2, "model_scope": SCOPE, "model_version": VERSION,
        "model_commit_sha": model_commit_sha, "commit_identity_verified": False,
        "started_at_utc": started, "frozen_at_utc": finished,
        "match_id": data["target"]["match_id"], "kickoff_utc": data["target"]["kickoff_utc"],
        "file_sha256": {p: digest(raw) for p, raw in payloads.items()},
        "source_sha256": before, "source_bundle_format": BUNDLE_FORMAT,
        "source_code_archived": True,
        "external_timestamp_verified": False,
        "production_ready": False,
    }
    root = Path(output_root)
    root.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".pending-", dir=root))
    destination = root / ("m100-" + uuid.uuid4().hex)
    try:
        for name, raw in payloads.items():
            (temp / name).write_bytes(raw)
        (temp / "manifest.json").write_bytes(encoded(manifest))
        temp.rename(destination)
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    return destination


def audit(directory):
    """Verify frozen bytes and fixture identity; replay only with matching code.

    Schema-1 archives remain tied to the old exact-current-source contract.
    Schema-2 archives store all declared source bytes and survive repository
    upgrades; if current code changed, frozen prediction recomputation is NOT
    claimed and no archived code is executed. This never opens production.
    """
    issues = []
    root = Path(directory)
    capsule_verified = False
    replay = "NOT_VERIFIED"
    capsule_count = 0
    try:
        manifest = json.loads((root / "manifest.json").read_bytes())
        if not isinstance(manifest, dict):
            raise ValueError("manifest must be an object")
        schema = manifest.get("schema_version")
        if schema not in (1, 2) or manifest.get("model_scope") != SCOPE:
            issues.append("unsupported_schema_or_model_scope")
        version = manifest.get("model_version")
        if (schema == 1 and version != VERSION) or (schema == 2 and
                (not isinstance(version, str) or not re.fullmatch(r"M100\.\d+\.\d+", version))):
            issues.append("model_version_mismatch")
        if not re.fullmatch(r"[0-9a-f]{40}", str(manifest.get("model_commit_sha", ""))):
            issues.append("invalid_commit_declaration")
        expected = manifest.get("source_sha256")
        if schema == 1:
            if expected != source_hashes():
                issues.append("source_snapshot_mismatch")
            replay = "LEGACY_CURRENT_CODE_ONLY"
        elif schema == 2:
            if manifest.get("source_bundle_format") != BUNDLE_FORMAT or manifest.get("source_code_archived") is not True:
                issues.append("missing_or_wrong_source_bundle_declaration")
        hashes = manifest.get("file_sha256")
        names = V2_FILES if schema == 2 else FILES
        if not isinstance(hashes, dict) or set(hashes) != set(names):
            raise ValueError("exact schema-specific archive file bindings required")
        values = {}
        for name in names:
            raw = (root / name).read_bytes()
            if not isinstance(hashes[name], str) or digest(raw) != hashes[name]:
                issues.append(name + "_hash_mismatch")
            values[name] = raw
        if schema == 2 and CAPSULE + "_hash_mismatch" not in issues:
            try:
                verified = verify_bundle(values[CAPSULE], expected)
                capsule_verified = verified["source_bytes_verified"]
                capsule_count = verified["source_file_count"]
            except (ValueError, TypeError) as exc:
                issues.extend(("source_snapshot_mismatch", "source_snapshot_error: " + str(exc)))
        data, prediction = json.loads(values["input.json"]), json.loads(values["prediction.json"])
        start, end, kickoff = [_instant(manifest.get(k)) for k in
                               ("started_at_utc", "frozen_at_utc", "kickoff_utc")]
        if start is None or end is None or kickoff is None or not start <= end < kickoff:
            issues.append("invalid_freeze_time_order")
        if _instant(data.get("analysis_at_utc")) != start:
            issues.append("input_cutoff_mismatch")
        target = data.get("target", {})
        if (target.get("match_id") != manifest.get("match_id")
                or _instant(target.get("kickoff_utc")) != kickoff):
            issues.append("fixture_identity_mismatch")
        if prediction.get("status") != "RESEARCH_ANALYZED" or prediction.get("production_ready") is not False:
            issues.append("invalid_research_prediction")
        if schema == 2 and not issues:
            if expected == source_hashes():
                replay = "RECOMPUTED_CURRENT_CODE"
            else:
                replay = "SKIPPED_CURRENT_CODE_CHANGED"
        elif schema == 1 and not issues:
            replay = "RECOMPUTED_CURRENT_CODE"
        if not issues and replay == "RECOMPUTED_CURRENT_CODE" and encoded(analyze(data)) != encoded(prediction):
            issues.append("recomputed_prediction_mismatch")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        issues.append("invalid_archive: " + str(exc))
    if issues:
        replay = "NOT_VERIFIED"
    return {"model_scope": SCOPE,
            "status": "BLOCKED" if issues else "STRUCTURE_PASS_WITH_TRUST_LIMITATION",
            "issues": issues, "source_snapshot_bytes_verified": capsule_verified,
            "source_file_count_in_capsule": capsule_count,
            "replay_verification": replay,
            "frozen_prediction_recomputed_with_current_code": not issues and replay == "RECOMPUTED_CURRENT_CODE",
            "captured_code_executed": False,
            "external_timestamp_verified": False, "production_ready": False,
            "limitations": [
                "Local clock, declared commit and archived sources are not external attestations.",
                "Historical code snapshots are NEVER executed. On code changes, original-version replay remains unverified.",
                "Byte integrity cannot establish predictive quality, an untouched holdout or upstream authentication."
            ]}

def score(directory, outcome, *, raw_source=None, require_raw_evidence=False):
    """Score a separate completed result without modifying frozen artifacts."""
    verification = audit(directory)
    if verification["issues"]:
        raise ValueError("archive audit failed: " + "; ".join(verification["issues"]))
    if not isinstance(outcome, dict):
        raise ValueError("completed outcome object required")
    root = Path(directory)
    data = json.loads((root / "input.json").read_bytes())
    prediction = json.loads((root / "prediction.json").read_bytes())
    target = data["target"]
    for key in ("match_id", "competition", "home_team", "away_team"):
        if outcome.get(key) != target.get(key):
            raise ValueError("outcome identity mismatch: " + key)
    kickoff = _instant(target["kickoff_utc"])
    if _instant(outcome.get("kickoff_utc")) != kickoff or outcome.get("completed") is not True:
        raise ValueError("matching kickoff and explicit completed status required")
    observed = _instant(outcome.get("retrieved_at_utc"))
    evaluated = _instant(now())
    if observed is None or evaluated is None or not kickoff < observed <= evaluated:
        raise ValueError("result retrieval must follow kickoff and not be in the future")
    from market_validation.common import _http_url
    if (not _http_url(outcome.get("source_url"))
            or not re.fullmatch(r"[0-9a-f]{64}", str(outcome.get("source_body_sha256", "")))):
        raise ValueError("result raw-source binding required")
    if any(type(outcome.get(k)) is not int or not 0 <= outcome[k] <= 50
           for k in ("home_goals", "away_goals")):
        raise ValueError("valid integer final goals required")
    if type(require_raw_evidence) is not bool:
        raise ValueError("invalid_raw_evidence_requirement")
    byte_binding = None
    if raw_source is not None:
        from scripts.m100_outcome_bytes import audit_outcome_bytes
        byte_binding = audit_outcome_bytes(outcome, raw_source, target=target)
    elif require_raw_evidence:
        raise ValueError("missing_raw_outcome_source_bytes")
    home, away = outcome["home_goals"], outcome["away_goals"]
    actual = "H" if home > away else "A" if home < away else "D"
    p = prediction["research_forecast"]["probabilities"]
    return {"status": "RESEARCH_RESULT_SCORED", "model_scope": SCOPE,
            "match_id": target["match_id"], "actual": actual,
            "probabilities": p,
            "actual_goals": {"home": home, "away": away},
            "frozen_goal_forecast": {
                "home": prediction["research_forecast"]["goal_forecast"]["home"],
                "away": prediction["research_forecast"]["goal_forecast"]["away"],
            },
            "log_loss": -math.log(max(p[actual], 1e-15)),
            "brier_sum_three_classes": sum((p[k] - (k == actual)) ** 2 for k in "HDA"),
            "top_choice_correct": max(p, key=p.get) == actual,
            "archive_manifest_sha256": digest((root / "manifest.json").read_bytes()),
            "outcome_sha256": digest(encoded(outcome)), "evaluated_at_utc": evaluated.isoformat(),
            "outcome_bytes_bound": byte_binding is not None,
            "outcome_raw_sha256": byte_binding["source_body_sha256"] if byte_binding else None,
            "source_snapshot_bytes_verified": verification["source_snapshot_bytes_verified"],
            "replay_verification": verification["replay_verification"],
            "frozen_prediction_recomputed_with_current_code": verification["frozen_prediction_recomputed_with_current_code"],
            "external_timestamp_verified": False, "outcome_source_authenticated": False,
            "untouched_holdout_verified": False, "production_ready": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("freeze")
    create.add_argument("--input", type=Path, required=True)
    create.add_argument("--output-root", type=Path, required=True)
    create.add_argument("--model-commit-sha", required=True)
    check = sub.add_parser("audit")
    check.add_argument("--archive", type=Path, required=True)
    evaluate = sub.add_parser("score")
    evaluate.add_argument("--archive", type=Path, required=True)
    evaluate.add_argument("--outcome", type=Path, required=True)
    evaluate.add_argument("--outcome-raw", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "freeze":
            path = freeze(json.loads(args.input.read_bytes()), args.output_root,
                          model_commit_sha=args.model_commit_sha)
            print(json.dumps({"archive": str(path.resolve()), "production_ready": False}))
            return 0
        if args.command == "score":
            result = score(args.archive, json.loads(args.outcome.read_bytes()),
                           raw_source=args.outcome_raw.read_bytes(),
                           require_raw_evidence=True)
            with args.output.open("xb") as stream:
                stream.write(encoded(result))
            print(json.dumps({"status": result["status"], "output": str(args.output.resolve())}))
            return 0
        result = audit(args.archive)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if result["issues"] else 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
