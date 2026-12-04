"""Restore exact earliest-frozen M100 research forecasts from durable Git archive.

Use this ONLY when the original GitHub Actions artifact is unavailable or
expired. Restored evidence must match the exact registered run index and the
original byte-for-byte freeze manifest/input/prediction/source ZIP. This does
not invent publisher timestamps, improve accuracy, or authorize production.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_durable_frozen_forecast_archive import (
    check, decode_frozen_blob,
)
from scripts.m100_prediction_archive import audit as audit_original
from scripts.m100_unique_forward_cohort import _registry_runs

RUN_ID = re.compile(r"[0-9]{5,20}\Z")
LABEL = re.compile(r"m100-[a-f0-9]{32}\Z")
PAYLOADS = (
    ("manifest", "manifest.json", "original_frozen_manifest_sha256"),
    ("input", "input.json", "original_frozen_input_sha256"),
    ("prediction", "prediction.json", "original_frozen_prediction_sha256"),
    ("source_code", "source_code.zip", "original_frozen_source_code_zip_sha256"),
)


def restore(registry, archive_index, archive_root, *, run_id, output_root):
    runs = _registry_runs(registry)
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id) or run_id not in runs:
        raise ValueError("restore_requires_registered_original_run")
    # Require byte-perfect verification of ALL SAVED first-owner runs.
    # The registry may have expanded since the archive was created; a missing
    # NEW run must not invalidate 34 ORIGINAL preserved prediction bundles.
    # check() rejects any partially saved owner-run and reports the new gap.
    verified = check(registry, archive_index, archive_root)
    if (verified["archived_original_owner_run_sets_complete"] is not True
            or verified["production_ready"] is not False):
        raise ValueError("original_durable_forecast_owner_runs_not_verified")
    run_rows = [r for r in archive_index["runs"] if r["run_id"] == run_id]
    if len(run_rows) != 1:
        raise ValueError("registered_earliest_owner_run_not_durably_saved")
    cases = [c for c in archive_index["cases"] if c["earliest_frozen_run"] == run_id]
    if not cases:
        raise ValueError("run_has_no_earliest_owned_frozen_forecasts")
    run = run_rows[0]
    index_bytes = decode_frozen_blob(
        archive_root, "index", run["original_index_sha256"])
    if run["original_index_sha256"] != runs[run_id]["sha"]:
        raise ValueError("restored_run_index_not_original_registry_identity")
    index = json.loads(index_bytes)
    if (str(index.get("github_run_id")) != run_id
            or index.get("production_ready") is not False
            or not isinstance(index.get("fixtures"), list)):
        raise ValueError("restored_index_identity_invalid")
    by_id = {c["match_id"]: c for c in cases}
    if set(by_id) - set(runs[run_id]["ids"]):
        raise ValueError("restored_forecast_not_in_original_run")

    destination = Path(output_root) / run_id
    # Never overwrite even a partially present downloaded artifact. The caller
    # must explicitly clear any failed download before asking for restoration.
    if destination.exists() or destination.is_symlink():
        raise ValueError("refusing_to_overwrite_original_download_or_prior_restore")
    output_base = Path(output_root)
    output_base.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".m100-durable-restore-", dir=output_base))
    restored = 0
    try:
        (stage / "frozen_research_index.json").write_bytes(index_bytes)
        for mid, c in sorted(by_id.items()):
            label = c["original_frozen_archive_id"]
            if not isinstance(label, str) or not LABEL.fullmatch(label):
                raise ValueError("unsafe_original_frozen_archive_label")
            original = [x for x in index["fixtures"]
                        if isinstance(x, dict) and x.get("match_id") == mid
                        and x.get("status") == "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"]
            if len(original) != 1 or original[0].get("research_archive") != label:
                raise ValueError("restored_earliest_fixture_does_not_match_run_index")
            folder = stage / "freezes" / label
            if folder.exists():
                raise ValueError("duplicate_original_frozen_archive_label")
            folder.mkdir(parents=True)
            for kind, filename, key in PAYLOADS:
                raw = decode_frozen_blob(archive_root, kind, c[key])
                (folder / filename).write_bytes(raw)
            result = audit_original(folder)
            if result.get("issues"):
                raise ValueError("restored_original_frozen_forecast_audit_failed:" +
                                 ",".join(result["issues"][:4]))
            restored += 1
        if restored != len(by_id):
            raise ValueError("restored_earliest_fixture_count_disagrees")
        # Rename only after the entire original run validates.
        stage.rename(destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return {
        "status": "ORIGINAL_EARLIEST_FREEZE_RESTORED_FROM_DURABLE_BYTES_RESEARCH",
        "run_id": run_id,
        "registered_run_index_sha256": runs[run_id]["sha"],
        "original_frozen_forecasts_restored": restored,
        "original_earliest_run_frozen_fixture_count": len(runs[run_id]["ids"]),
        "current_full_registry_original_archive_complete": (
            verified["complete_for_all_first_frozen_forecasts"]),
        "current_registry_missing_original_owner_runs": (
            verified["missing_earliest_owner_run_ids"]),
        "current_registry_missing_original_forecast_count": (
            verified["missing_earliest_frozen_forecasts"]),
        "recreated_later_duplicate_forecasts": False,
        "used_original_workflow_artifact": False,
        "upstream_publisher_authenticated": False,
        "freeze_time_independently_verified": False,
        "production_ready": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry", type=Path, required=True)
    p.add_argument("--archive-index", type=Path, required=True)
    p.add_argument("--archive-root", type=Path, required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--output-root", type=Path, required=True)
    p.add_argument("--audit-output", type=Path, required=True)
    args = p.parse_args(argv)
    if args.audit_output.exists():
        print("refusing_to_overwrite_original_restore_audit", file=sys.stderr)
        return 2
    try:
        registry = json.loads(args.registry.read_bytes())
        index = json.loads(args.archive_index.read_bytes())
        result = restore(registry, index, args.archive_root,
                         run_id=args.run_id, output_root=args.output_root)
        args.audit_output.parent.mkdir(parents=True, exist_ok=True)
        args.audit_output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("ORIGINAL_FREEZE_RESTORE_BLOCKED: " + str(exc)[:260], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
