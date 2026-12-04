#!/usr/bin/env python3
"""Create one immutable, future-only M100 research cohort before its outcomes exist.

This index is not an official model release or an authenticated holdout. It preserves
the earliest eligible frozen capsule for each fixture and never appends fixtures after
the cohort has been created.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import shutil
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_prediction_archive import SCOPE, audit


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _read_json(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=_unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("nonfinite_json")))


def _instant(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timezone_aware_timestamp_required")
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timezone_aware_timestamp_required")
    return parsed.astimezone(timezone.utc)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _safe_child(root, relative):
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError("relative_archive_path_required")
    root = Path(root).resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root) or target == root:
        raise ValueError("archive_path_escapes_root")
    return target


def _audit_archive(path, expected_match_id):
    result = audit(path)
    if result.get("issues"):
        raise ValueError("frozen_archive_audit_failed:" + ";".join(result["issues"][:8]))
    manifest_path = Path(path) / "manifest.json"
    manifest_raw = manifest_path.read_bytes()
    manifest = _read_json(manifest_path)
    if manifest.get("match_id") != expected_match_id:
        raise ValueError("frozen_archive_match_id_mismatch")
    return manifest, _sha(manifest_raw)


def _validate_existing(index, root):
    if not isinstance(index, dict) or index.get("schema_version") != 1 or index.get("model_scope") != SCOPE:
        raise ValueError("existing_m100_evidence_index_schema_invalid")
    planned = index.get("planned_match_ids")
    entries = index.get("entries")
    if (not isinstance(planned, list) or not planned
            or any(not isinstance(x, str) or not x for x in planned)
            or len(planned) != len(set(planned))
            or not isinstance(entries, list) or len(entries) != len(planned)):
        raise ValueError("existing_m100_evidence_index_cohort_invalid")
    by_id = {}
    seen_archives = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("existing_m100_evidence_entry_invalid")
        match_id = entry.get("match_id")
        if match_id not in planned or match_id in by_id:
            raise ValueError("existing_m100_evidence_entry_identity_invalid")
        relative_archive = entry.get("archive")
        if relative_archive in seen_archives:
            raise ValueError("duplicate_evidence_archive_path")
        seen_archives.add(relative_archive)
        folder = _safe_child(root, relative_archive)
        manifest, manifest_sha = _audit_archive(folder, match_id)
        if entry.get("frozen_manifest_sha256") != manifest_sha:
            raise ValueError("existing_evidence_manifest_hash_mismatch")
        if _instant(entry.get("kickoff_utc")) != _instant(manifest.get("kickoff_utc")):
            raise ValueError("existing_evidence_kickoff_mismatch")
        if entry.get("outcome") is None and entry.get("outcome_raw") is not None:
            raise ValueError("raw_outcome_without_normalized_outcome")
        if entry.get("outcome") is not None and entry.get("outcome_raw") is None:
            raise ValueError("normalized_outcome_without_raw_source")
        by_id[match_id] = entry
    if set(by_id) != set(planned):
        raise ValueError("existing_m100_evidence_entries_do_not_match_plan")
    return len(planned)


def predeclare(*, frozen_index, freeze_root, evidence_root, index_path,
               min_hours=2.0, at_time=None):
    frozen_index = Path(frozen_index)
    freeze_root = Path(freeze_root)
    evidence_root = Path(evidence_root)
    index_path = Path(index_path)
    if not isinstance(min_hours, (int, float)) or isinstance(min_hours, bool) or min_hours < 0:
        raise ValueError("minimum_kickoff_buffer_hours_must_be_nonnegative")
    root = index_path.parent.resolve()
    now = _instant(at_time) if at_time is not None else datetime.now(timezone.utc)

    # A committed cohort is immutable. Later runs only verify it; they never add
    # fixtures after seeing which outcomes are available.
    if index_path.exists():
        existing = _read_json(index_path)
        count = _validate_existing(existing, root)
        return {
            "status": "EXISTING_COHORT_FROZEN",
            "planned_matches": count,
            "new_matches_added": 0,
            "index_sha256": _sha(index_path.read_bytes()),
            "production_ready": False,
        }

    raw_index = frozen_index.read_bytes()
    report = _read_json(frozen_index)
    if (report.get("status") != "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION"
            or report.get("production_ready") is not False
            or report.get("m100_release_gate_remains_closed") is not True):
        raise ValueError("valid_nonproduction_forward_freeze_report_required")
    archive_audit = report.get("historical_source_archive_audit")
    if (report.get("historical_source_original_raw_bytes_archived") is not True
            or not isinstance(archive_audit, dict)
            or archive_audit.get("all_sources_archived") is not True):
        raise ValueError("complete_verified_historical_source_archive_required")
    fixtures = report.get("fixtures")
    if not isinstance(fixtures, list):
        raise ValueError("frozen_fixture_list_required")

    cutoff = now + timedelta(hours=float(min_hours))
    eligible = []
    seen = set()
    for fixture in fixtures:
        if not isinstance(fixture, dict) or fixture.get("status") != "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY":
            continue
        if fixture.get("real_forecast_frozen") is not True:
            continue
        match_id = fixture.get("match_id")
        if not isinstance(match_id, str) or not match_id or match_id in seen:
            continue
        kickoff_value = fixture.get("espn_kickoff_utc")
        kickoff = _instant(kickoff_value)
        if kickoff <= cutoff:
            continue
        archive_name = fixture.get("research_archive")
        if not isinstance(archive_name, str) or not re.fullmatch(r"m100-[a-f0-9]{32}", archive_name):
            continue
        source_folder = _safe_child(freeze_root, archive_name)
        manifest, manifest_sha = _audit_archive(source_folder, match_id)
        if fixture.get("manifest_sha256") != manifest_sha:
            raise ValueError("frozen_index_manifest_hash_mismatch")
        if manifest.get("kickoff_utc") != kickoff_value:
            raise ValueError("frozen_archive_kickoff_mismatch")
        frozen_at = _instant(manifest.get("frozen_at_utc"))
        if frozen_at >= kickoff:
            raise ValueError("forecast_was_not_frozen_before_kickoff")
        eligible.append((kickoff, match_id, archive_name, source_folder, manifest_sha))
        seen.add(match_id)

    eligible.sort(key=lambda item: (item[0], item[1]))
    if not eligible:
        return {
            "status": "NO_ELIGIBLE_FUTURE_FIXTURES",
            "planned_matches": 0,
            "new_matches_added": 0,
            "minimum_kickoff_utc": cutoff.isoformat(),
            "production_ready": False,
        }

    evidence_root.mkdir(parents=True, exist_ok=True)
    entries = []
    for kickoff, match_id, archive_name, source_folder, manifest_sha in eligible:
        destination = evidence_root / archive_name
        if destination.exists():
            _, existing_sha = _audit_archive(destination, match_id)
            if existing_sha != manifest_sha:
                raise ValueError("existing_evidence_archive_differs_from_frozen_capsule")
        else:
            shutil.copytree(source_folder, destination)
            _, copied_sha = _audit_archive(destination, match_id)
            if copied_sha != manifest_sha:
                raise ValueError("copied_evidence_archive_hash_mismatch")
        relative_archive = (evidence_root.resolve().relative_to(root) / archive_name).as_posix()
        entries.append({
            "match_id": match_id,
            "archive": relative_archive,
            "outcome": None,
            "outcome_raw": None,
            "outcome_receipt": None,
            "source_adapter": None,
            "kickoff_utc": kickoff.isoformat(),
            "frozen_manifest_sha256": manifest_sha,
        })

    index = {
        "schema_version": 1,
        "model_scope": SCOPE,
        "status": "PREDECLARED_FORWARD_RESEARCH_COHORT_PENDING_OUTCOMES",
        "cohort_protocol": "immutable_first_future_batch_with_kickoff_buffer_v1",
        "predeclared_at_utc": now.isoformat(),
        "minimum_kickoff_buffer_hours": float(min_hours),
        "minimum_kickoff_utc": cutoff.isoformat(),
        "source_frozen_index_sha256": _sha(raw_index),
        "source_freeze_run_id": str(report.get("github_run_id") or ""),
        "planned_match_ids": [entry["match_id"] for entry in entries],
        "entries": entries,
        "source_dataset_original_bytes_verified": True,
        "source_identity_authenticated": False,
        "source_clock_authenticated": False,
        "untouched_holdout_verified": False,
        "production_ready": False,
        "note": "This is a fixed prospective research cohort, not an authenticated untouched holdout. Planned fixtures are not appended after the index is committed; outcomes remain pending until native source bytes and receipts are independently bound.",
    }
    index_path.parent.mkdir(parents=True, exist_ok=True)
    temp = index_path.with_suffix(index_path.suffix + ".tmp")
    temp.write_text(json.dumps(index, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")
    temp.replace(index_path)
    return {
        "status": index["status"],
        "planned_matches": len(entries),
        "new_matches_added": len(entries),
        "minimum_kickoff_utc": cutoff.isoformat(),
        "index_sha256": _sha(index_path.read_bytes()),
        "production_ready": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen-index", required=True, type=Path)
    parser.add_argument("--freeze-root", required=True, type=Path)
    parser.add_argument("--evidence-root", required=True, type=Path)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--min-hours", type=float, default=2.0)
    args = parser.parse_args(argv)
    try:
        report = predeclare(frozen_index=args.frozen_index, freeze_root=args.freeze_root,
                            evidence_root=args.evidence_root, index_path=args.index,
                            min_hours=args.min_hours)
    except Exception as exc:
        print(json.dumps({"status": "PREDECLARED_COHORT_BLOCKED", "error": str(exc)[:300]},
                         ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
