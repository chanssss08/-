"""Audit *local original bytes* before publishing a prospective fixture index.

Run after ESPN raw capture. Block a publication if a source archive is missing,
mutated, or fails the extracted fixture identity check. This does not verify
remote publisher authenticity, trusted historical timestamps or model accuracy.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fixture_source_bytes import verify_fixture_source_bytes
from scripts.extract_espn_snapshot import extract

CAPTURE_PATH = re.compile(r"^captures/espn-[a-z0-9.]+-[0-9a-f]{32}$")
MAX_BODY = 2_000_000
MAX_RECEIPT = 50_000


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _payload(root, relative):
    if not isinstance(relative, str) or not CAPTURE_PATH.fullmatch(relative):
        raise ValueError("invalid_raw_archive_reference")
    path = root / relative
    if path.is_symlink() or not path.is_dir() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("missing_or_escaping_raw_capture_directory")
    files = []
    for name, limit in (("receipt.json", MAX_RECEIPT), ("response.bin", MAX_BODY)):
        file = path / name
        if (not file.is_file() or file.is_symlink()
                or not file.resolve().is_relative_to(root.resolve())
                or not 0 < file.stat().st_size <= limit):
            raise ValueError("missing_or_invalid_original_capture_file")
        files.append(file.read_bytes())
    return files


def audit(root, *, now_utc=None):
    root = Path(root)
    cutoff = now_utc or datetime.now(timezone.utc)
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("timezone_aware_audit_time_required")
    report = {
        "status": "BLOCKED_ORIGINAL_SOURCE_BYTES",
        "source_scope": "ESPN_RAW_FIXTURE_CAPTURE_AUDIT_ONLY",
        "production_ready": False, "provider_authenticated": False,
        "trusted_source_timestamp_verified": False,
        "source_index_sha256": None,
        "capture_count": 0, "fixture_count": 0,
        "byte_bound_source_captures": 0, "byte_bound_fixtures": 0,
        "issues": [],
    }
    try:
        index_bytes = (root / "forward_index.json").read_bytes()
        report["source_index_sha256"] = _digest(index_bytes)
        data = json.loads(index_bytes)
        if (not isinstance(data, dict) or data.get("schema_version") != 1
                or not isinstance(data.get("source_captures"), list)
                or not isinstance(data.get("fixtures"), list)):
            raise ValueError("invalid_or_missing_forward_index")
        captures, fixtures = data["source_captures"], data["fixtures"]
        report["capture_count"], report["fixture_count"] = len(captures), len(fixtures)
        if (not captures or type(data.get("raw_captures_saved")) is not int
                or data["raw_captures_saved"] != len(captures)
                or type(data.get("scheduled_fixtures_observed")) is not int
                or data["scheduled_fixtures_observed"] != len(fixtures)):
            raise ValueError("forward_index_counts_disagree")
        bundle_map = {}
        for row in captures:
            if not isinstance(row, dict):
                raise ValueError("malformed_forward_source_capture")
            path = row.get("raw_capture_dir")
            if path in bundle_map:
                raise ValueError("duplicate_source_capture_directory")
            receipt_bytes, response_bytes = _payload(root, path)
            if (_digest(receipt_bytes) != row.get("receipt_sha256")
                    or _digest(response_bytes) != row.get("raw_body_sha256")):
                raise ValueError("original_capture_hash_conflict")
            league = row.get("league")
            if not isinstance(league, str) or not re.fullmatch(r"[a-z]+\.[0-9]+", league):
                raise ValueError("unsupported_forward_league")
            parsed = extract(root / path, league)
            if (parsed["source_receipt_sha256"] != row["receipt_sha256"]
                    or parsed["source_body_sha256"] != row["raw_body_sha256"]
                    or parsed["retrieved_at_utc"] != row.get("retrieved_at_utc")):
                raise ValueError("source_extraction_receipt_mismatch")
            bundle_map[path] = {
                "receipt_base64": base64.b64encode(receipt_bytes).decode("ascii"),
                "response_base64": base64.b64encode(response_bytes).decode("ascii")}
            report["byte_bound_source_captures"] += 1
        for fixture in fixtures:
            if not isinstance(fixture, dict) or not isinstance(fixture.get("observations"), list):
                raise ValueError("invalid_fixture_evidence_index")
            references = {x.get("raw_capture_dir") for x in fixture["observations"]
                          if isinstance(x, dict)}
            if not references or not references.issubset(bundle_map):
                raise ValueError("fixture_has_missing_original_capture")
            selected = {ref: bundle_map[ref] for ref in references}
            checked = verify_fixture_source_bytes(
                fixture, selected, analysis_at_utc=cutoff.isoformat())
            if not checked["eligible"] or checked["verified_captures"] != len(references):
                raise ValueError("fixture_not_bound_to_original_bytes:" +
                                 ";".join(checked.get("issues", []))[:160])
            report["byte_bound_fixtures"] += 1
        report["status"] = "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED"
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        report["issues"].append(str(exc)[:230])
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("refusing to overwrite an existing raw audit", file=sys.stderr)
        return 2
    result = audit(args.root)
    try:
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except OSError as exc:
        print(f"raw audit write error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: result[k] for k in
                      ("status", "capture_count", "fixture_count",
                       "byte_bound_source_captures", "byte_bound_fixtures", "issues")}))
    return 0 if result["status"] == "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
