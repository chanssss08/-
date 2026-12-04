#!/usr/bin/env python3
"""Backfill immutable Understat JSON response bodies without rewriting xG rows.

A historical body is archived only if its hash and byte count match the existing
import manifest and every imported row can be reproduced from that body. Provider
changes are recorded as mismatches; they never silently replace prior data.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import time

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.import_understat_xg import fetch_json, OUT, DEST, MANIFEST, LEAGUES, SEASONS
from scripts.understat_source_archive import (
    ARCHIVE_MANIFEST, add_mismatches, merge_source_bodies,
    verify_source_archive, verify_source_body,
)


def _read_rows():
    with DEST.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def backfill():
    if not DEST.exists() or not MANIFEST.exists():
        raise ValueError("historical_xg_archive_and_manifest_required")
    manifest = json.loads(MANIFEST.read_bytes())
    rows = _read_rows()
    sources = manifest.get("sources")
    if not isinstance(sources, list) or not rows or len(rows) != manifest.get("records_imported"):
        raise ValueError("invalid_historical_xg_manifest_or_rows")

    # Verify any existing archive before extending it. Never overwrite corrupted
    # entries or use a partial archive to claim complete byte coverage.
    existing_audit = verify_source_archive(
        OUT, sources, rows, require_all=manifest.get("raw_response_bytes_archived") is True,
        expected_source_count=len(LEAGUES) * len(SEASONS))
    archive_path = OUT / ARCHIVE_MANIFEST
    existing_doc = json.loads(archive_path.read_bytes()) if archive_path.exists() else {"entries": []}
    archived_keys = {
        (entry.get("league"), entry.get("season_start_year"))
        for entry in existing_doc.get("entries", [])
        if isinstance(entry, dict)
    }
    captured, mismatches = [], []
    for source in sources:
        season = source.get("season_start_year")
        if type(season) is not int or season >= 2026:
            continue
        key = (source.get("league"), season)
        if key in archived_keys:
            continue
        try:
            raw = fetch_json(source["url"])
            observed_sha = hashlib.sha256(raw).hexdigest()
            if observed_sha != source.get("sha256") or len(raw) != source.get("source_bytes"):
                mismatches.append({
                    "league": source["league"], "season_start_year": season,
                    "source_url": source["url"], "reason": "SOURCE_BODY_CHANGED_SINCE_XG_IMPORT",
                    "expected_sha256": source.get("sha256"), "observed_sha256": observed_sha,
                    "expected_bytes": source.get("source_bytes"), "observed_bytes": len(raw),
                })
                continue
            verify_source_body(source, raw, rows)
            captured.append((source, raw))
        except Exception as exc:
            mismatches.append({
                "league": source.get("league"), "season_start_year": season,
                "source_url": source.get("url"), "reason": "SOURCE_BODY_CAPTURE_OR_BINDING_FAILED",
                "detail": str(exc)[:240],
            })
        finally:
            time.sleep(0.25)

    archive_doc = merge_source_bodies(
        OUT, sources, rows, captured,
        expected_source_count=len(LEAGUES) * len(SEASONS))
    if mismatches:
        archive_doc = add_mismatches(OUT, sources, mismatches)
    audit = verify_source_archive(
        OUT, sources, rows, expected_source_count=len(LEAGUES) * len(SEASONS))
    manifest["raw_response_bytes_archived"] = audit["all_sources_archived"]
    manifest["raw_response_archive_manifest"] = ARCHIVE_MANIFEST if audit["archived_source_count"] else None
    manifest["raw_response_archive_coverage"] = {
        "archived_sources": audit["archived_source_count"],
        "expected_sources": audit["source_count"],
        "all_sources_archived": audit["all_sources_archived"],
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "status": audit["status"], "new_historical_bodies_archived": len(captured),
        "archived_sources": audit["archived_source_count"], "expected_sources": audit["source_count"],
        "verified_imported_rows": audit["verified_imported_rows"],
        "mismatch_count": len(mismatches), "mismatches": mismatches[:12],
        "manifest_raw_response_bytes_archived": manifest["raw_response_bytes_archived"],
        "production_ready": False,
    }


def main():
    try:
        report = backfill()
    except Exception as exc:
        print(json.dumps({"status": "UNDERSTAT_SOURCE_ARCHIVE_BACKFILL_BLOCKED",
                          "error": str(exc)[:300]}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
