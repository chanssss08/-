"""Persistent byte-bound archive for the exact Understat JSON bodies used by the importer.

Gzip is storage encoding only. SHA-256 and source_bytes refer to the uncompressed
JSON response body that the importer parses, not a publisher timestamp or source
authentication claim.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
import re

ARCHIVE_DIR = "understat_source_archive"
ARCHIVE_MANIFEST = "understat_source_archive_manifest.json"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate_json_key:" + key)
        out[key] = value
    return out


def _key(source):
    return (source.get("league"), source.get("season_start_year"))


def _source_map(sources):
    result = {}
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("invalid_source_manifest_entry")
        league, season, code = source.get("league"), source.get("season_start_year"), source.get("league_code")
        if (not isinstance(league, str) or type(season) is not int
                or not isinstance(code, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", code)
                or source.get("status") != "imported"
                or not re.fullmatch(r"[0-9a-f]{64}", str(source.get("sha256", "")))
                or type(source.get("source_bytes")) is not int or source["source_bytes"] <= 0
                or type(source.get("records_imported")) is not int or source["records_imported"] < 0
                or source.get("url") != f"https://understat.com/getLeagueData/{code}/{season}"
                or _key(source) in result):
            raise ValueError("invalid_or_duplicate_source_manifest_entry")
        result[_key(source)] = source
    if not result:
        raise ValueError("empty_source_manifest")
    return result


def verify_source_body(source, raw, rows):
    """Bind every imported xG row for one source to its original JSON payload."""
    if not isinstance(raw, bytes):
        raise ValueError("source_body_must_be_bytes")
    if _sha(raw) != source.get("sha256") or len(raw) != source.get("source_bytes"):
        raise ValueError("source_body_hash_or_size_mismatch")
    payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(payload, dict):
        raise ValueError("source_body_must_be_json_object")
    dates = payload.get("dates") or payload.get("datesData")
    if not isinstance(dates, list):
        raise ValueError("source_body_missing_dates")
    completed = {}
    for index, item in enumerate(dates):
        if not isinstance(item, dict) or not item.get("isResult"):
            continue
        identifier = item.get("id")
        if identifier is None or not str(identifier):
            continue
        identifier = str(identifier)
        if identifier in completed:
            raise ValueError("duplicate_completed_source_match_id")
        completed[identifier] = (index, item)
    source_rows = [
        row for row in rows
        if isinstance(row, dict) and row.get("league") == source["league"]
        and row.get("season_start_year") == source["season_start_year"]
    ]
    if len(source_rows) != source["records_imported"]:
        raise ValueError("source_archive_imported_row_count_mismatch")
    seen = set()
    for row in source_rows:
        identifier = row.get("source_match_id")
        if not isinstance(identifier, str) or identifier in seen:
            raise ValueError("duplicate_or_missing_imported_source_match_id")
        seen.add(identifier)
        original_pair = completed.get(identifier)
        if original_pair is None:
            raise ValueError("imported_match_missing_from_source_body")
        _, item = original_pair
        home, away = item.get("h") or {}, item.get("a") or {}
        goals, xg = item.get("goals") or {}, item.get("xG") or {}
        try:
            original_date = str(item.get("datetime") or item.get("date") or "")[:10]
            original_goals = (int(goals["h"]), int(goals["a"]))
            original_xg = (round(float(xg["h"]), 6), round(float(xg["a"]), 6))
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("invalid_original_source_measurement") from exc
        expected_page_url = f"https://understat.com/league/{source['league_code']}/{source['season_start_year']}"
        if (row.get("source") != "Understat"
                or row.get("source_url") != expected_page_url
                or row.get("date") != original_date
                or row.get("home_team") != home.get("title")
                or row.get("away_team") != away.get("title")
                or row.get("home_goals") != original_goals[0]
                or row.get("away_goals") != original_goals[1]
                or type(row.get("home_xg")) not in (int, float)
                or type(row.get("away_xg")) not in (int, float)
                or not math.isfinite(row["home_xg"]) or not math.isfinite(row["away_xg"])
                or round(row["home_xg"], 6) != original_xg[0]
                or round(row["away_xg"], 6) != original_xg[1]):
            raise ValueError("imported_row_differs_from_source_body")
    return len(source_rows)


def _safe_archive_path(root, relative):
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError("invalid_archive_relative_path")
    base = Path(root).resolve()
    path = (base / relative).resolve()
    if not path.is_relative_to(base) or path == base:
        raise ValueError("archive_path_escapes_root")
    return path


def _read_archive_manifest(root):
    path = Path(root) / ARCHIVE_MANIFEST
    if not path.exists():
        return {"schema_version": 1, "status": "PARTIAL_SOURCE_BODY_ARCHIVE",
                "entries": [], "mismatches": [], "production_ready": False}
    doc = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    if doc.get("schema_version") != 1 or not isinstance(doc.get("entries"), list):
        raise ValueError("invalid_understat_source_archive_manifest")
    return doc


def verify_source_archive(root, sources, rows, *, require_all=False, expected_source_count=None):
    """Verify archive bytes and extracted records. Does not authenticate publisher identity or clocks."""
    root = Path(root)
    source_map = _source_map(sources)
    expected_count = len(source_map) if expected_source_count is None else expected_source_count
    if type(expected_count) is not int or expected_count < len(source_map):
        raise ValueError("invalid_expected_source_count")
    path = root / ARCHIVE_MANIFEST
    if not path.exists():
        if require_all:
            raise ValueError("understat_source_archive_manifest_missing")
        return {
            "status": "SOURCE_BODY_ARCHIVE_NOT_AVAILABLE",
            "archived_source_count": 0, "source_count": expected_count,
            "coverage": 0.0, "all_sources_archived": False,
            "verified_imported_rows": 0, "source_authenticated": False,
            "publisher_time_authenticated": False, "production_ready": False,
        }
    doc = _read_archive_manifest(root)
    if doc.get("expected_source_count", expected_count) != expected_count:
        raise ValueError("source_archive_expected_count_mismatch")
    entries = {}
    verified_rows = 0
    for entry in doc["entries"]:
        if not isinstance(entry, dict):
            raise ValueError("invalid_source_archive_entry")
        key = _key(entry)
        if key in entries or key not in source_map:
            raise ValueError("duplicate_or_unexpected_source_archive_entry")
        source = source_map[key]
        if (entry.get("source_sha256") != source["sha256"]
                or entry.get("source_bytes") != source["source_bytes"]
                or entry.get("source_url") != source["url"]):
            raise ValueError("source_archive_manifest_differs_from_xg_manifest")
        relative = entry.get("archive_path")
        archive_path = _safe_archive_path(root, relative)
        packed = archive_path.read_bytes()
        if (_sha(packed) != entry.get("archive_sha256")
                or len(packed) != entry.get("archive_bytes")):
            raise ValueError("compressed_source_archive_hash_or_size_mismatch")
        try:
            raw = gzip.decompress(packed)
        except (OSError, EOFError) as exc:
            raise ValueError("source_archive_gzip_decode_failed") from exc
        verified_rows += verify_source_body(source, raw, rows)
        entries[key] = entry
    missing = sorted(f"{league}:{season}" for league, season in set(source_map) - set(entries))
    if len(source_map) < expected_count:
        missing.append(f"SOURCE_MANIFEST_ENTRIES_MISSING:{expected_count-len(source_map)}")
    all_archived = not missing and len(entries) == len(source_map) == expected_count
    if require_all and not all_archived:
        raise ValueError("understat_source_archive_incomplete:" + ",".join(missing[:10]))
    return {
        "status": "ALL_SOURCE_BODY_BYTES_VERIFIED" if all_archived else "PARTIAL_SOURCE_BODY_BYTES_VERIFIED",
        "archived_source_count": len(entries), "source_count": expected_count,
        "coverage": round(len(entries) / expected_count, 6) if expected_count else 0.0,
        "all_sources_archived": all_archived, "missing_sources": missing,
        "verified_imported_rows": verified_rows,
        "source_authenticated": False, "publisher_time_authenticated": False,
        "historical_prematch_availability_verified": False, "production_ready": False,
    }


def merge_source_bodies(root, sources, rows, captured_bodies, *, expected_source_count=None):
    """Persist newly fetched bodies and retain only existing entries matching current source hashes."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    source_map = _source_map(sources)
    expected_count = len(source_map) if expected_source_count is None else expected_source_count
    if type(expected_count) is not int or expected_count < len(source_map):
        raise ValueError("invalid_expected_source_count")
    old = _read_archive_manifest(root)
    entries = {}
    for entry in old["entries"]:
        key = _key(entry)
        if key not in source_map:
            continue
        source = source_map[key]
        if (entry.get("source_sha256") != source["sha256"]
                or entry.get("source_bytes") != source["source_bytes"]
                or entry.get("source_url") != source["url"]):
            continue
        # Existing matching entries must verify; corruption is not silently dropped.
        _verify_entry(root, source, entry, rows)
        entries[key] = entry
    captured = {}
    for source, raw in captured_bodies:
        key = _key(source)
        if key not in source_map or key in captured:
            raise ValueError("unexpected_or_duplicate_captured_source_body")
        canonical = source_map[key]
        if (source.get("sha256") != canonical["sha256"]
                or source.get("source_bytes") != canonical["source_bytes"]
                or source.get("url") != canonical["url"]):
            raise ValueError("captured_body_source_metadata_mismatch")
        captured[key] = raw
    now = datetime.now(timezone.utc).isoformat()
    for key, raw in captured.items():
        source = source_map[key]
        verified_rows = verify_source_body(source, raw, rows)
        code = source["league_code"]
        relative = f"{ARCHIVE_DIR}/{code}_{source['season_start_year']}.json.gz"
        packed = gzip.compress(raw, compresslevel=9, mtime=0)
        existing_entry = entries.get(key)
        if (existing_entry is not None
                and existing_entry.get("archive_sha256") == _sha(packed)
                and existing_entry.get("archive_bytes") == len(packed)):
            continue
        destination = _safe_archive_path(root, relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_suffix(destination.suffix + ".tmp")
        temp.write_bytes(packed)
        temp.replace(destination)
        entries[key] = {
            "league_code": code, "league": source["league"],
            "season_start_year": source["season_start_year"],
            "source_url": source["url"], "source_sha256": source["sha256"],
            "source_bytes": source["source_bytes"], "archive_path": relative,
            "archive_sha256": _sha(packed), "archive_bytes": len(packed),
            "verified_imported_rows": verified_rows, "archived_at_utc": now,
        }
    missing = sorted(f"{league}:{season}" for league, season in set(source_map) - set(entries))
    if len(source_map) < expected_count:
        missing.append(f"SOURCE_MANIFEST_ENTRIES_MISSING:{expected_count-len(source_map)}")
    all_archived = not missing and len(entries) == len(source_map) == expected_count
    doc = {
        "schema_version": 1,
        "status": "ALL_SOURCE_BODY_BYTES_ARCHIVED" if all_archived else "PARTIAL_SOURCE_BODY_ARCHIVE",
        "generated_at_utc": now, "source_project": "Understat",
        "storage_encoding": "gzip", "hash_basis": "uncompressed JSON response body bytes parsed by importer",
        "expected_source_count": expected_count, "archived_source_count": len(entries),
        "all_sources_archived": all_archived,
        "entries": sorted(entries.values(), key=lambda x: (x["season_start_year"], x["league_code"])),
        "missing_sources": missing,
        "mismatches": [item for item in old.get("mismatches", [])
                       if (item.get("league"), item.get("season_start_year")) not in entries],
        "source_authenticated": False, "publisher_time_authenticated": False,
        "historical_prematch_availability_verified": False, "production_ready": False,
    }
    comparison = dict(doc)
    comparison["generated_at_utc"] = old.get("generated_at_utc")
    if old.get("generated_at_utc") and comparison == old:
        return old
    (root / ARCHIVE_MANIFEST).write_text(
        json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return doc


def _verify_entry(root, source, entry, rows):
    path = _safe_archive_path(root, entry.get("archive_path"))
    packed = path.read_bytes()
    if _sha(packed) != entry.get("archive_sha256") or len(packed) != entry.get("archive_bytes"):
        raise ValueError("compressed_source_archive_hash_or_size_mismatch")
    try:
        raw = gzip.decompress(packed)
    except (OSError, EOFError) as exc:
        raise ValueError("source_archive_gzip_decode_failed") from exc
    return verify_source_body(source, raw, rows)


def add_mismatches(root, sources, mismatches):
    """Persist mismatch diagnostics without replacing the existing extracted xG archive."""
    root = Path(root)
    source_map = _source_map(sources)
    doc = _read_archive_manifest(root)
    existing = {_key(x): x for x in doc["mismatches"] if isinstance(x, dict)}
    for item in mismatches:
        key = (item.get("league"), item.get("season_start_year"))
        if key in source_map:
            existing[key] = item
    doc["mismatches"] = sorted(existing.values(), key=lambda x: (x["season_start_year"], x["league"]))
    doc["status"] = "PARTIAL_SOURCE_BODY_ARCHIVE"
    doc["expected_source_count"] = doc.get("expected_source_count", len(source_map))
    doc["archived_source_count"] = len(doc["entries"])
    doc["all_sources_archived"] = False
    comparison = dict(doc)
    comparison["generated_at_utc"] = doc.get("generated_at_utc")
    if comparison == _read_archive_manifest(root) and doc.get("generated_at_utc"):
        return doc
    doc["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    (root / ARCHIVE_MANIFEST).write_text(
        json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return doc
