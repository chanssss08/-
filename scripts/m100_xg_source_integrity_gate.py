"""M100 P1.6 offline Understat original-byte vs extracted-xG integrity gate.

This validates *local archived bytes*, not authentic publisher identity, the
historical publication clock, model accuracy, or real prematch availability.
No network, bookmaker pricing or starting lineups are involved.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.understat_source_archive import verify_source_archive, _unique

LEAGUES = {
    "EPL": "england_premier_league",
    "La_Liga": "spain_la_liga",
    "Bundesliga": "germany_bundesliga",
    "Serie_A": "italy_serie_a",
    "Ligue_1": "france_ligue_1",
}
YEARS = tuple(range(2018, 2027))
MAX_DATASET_BYTES = 150_000_000
MAX_RECORDS = 50_000


def _read_json(path):
    return json.loads(path.read_bytes(), object_pairs_hook=_unique)


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify_local_xg(data_root, *, leagues=LEAGUES, years=YEARS):
    """Bind declared season/league counts to source bodies and every xG row.

    The normal command requires all five leagues x 2018..2026; compact synthetic
    tests may override the expected grid to prove the verifier fails closed.
    """
    root = Path(data_root).resolve()
    _require(isinstance(leagues, dict) and leagues and
             all(isinstance(k, str) and k and isinstance(v, str) and v
                 for k, v in leagues.items()) and len(set(leagues.values())) == len(leagues),
             "invalid_declared_leagues")
    _require(isinstance(years, (tuple, list)) and years and
             all(type(y) is int and 1900 <= y <= 2100 for y in years) and
             list(years) == sorted(set(years)), "invalid_declared_seasons")
    m_path = root / "understat_xg_manifest.json"
    archive_path = root / "understat_source_archive_manifest.json"
    manifest = _read_json(m_path)
    source_archive = _read_json(archive_path)
    _require(isinstance(manifest, dict) and isinstance(source_archive, dict),
             "invalid_manifest_objects")
    _require(manifest.get("dataset") == "understat_xg_2018_2026.jsonl" and
             manifest.get("scope", {}).get("leagues") == leagues and
             manifest.get("scope", {}).get("seasons_start_year") == list(years),
             "xg_manifest_scope_mismatch")
    sources = manifest.get("sources")
    expected = len(leagues) * len(years)
    _require(isinstance(sources, list) and len(sources) == expected and
             set((s.get("league_code"), s.get("league"), s.get("season_start_year"))
                 for s in sources if isinstance(s, dict)) ==
             {(code, league, y) for code, league in leagues.items() for y in years},
             "incomplete_or_duplicate_source_grid")
    _require(source_archive.get("expected_source_count") == expected and
             source_archive.get("archived_source_count") == expected and
             source_archive.get("all_sources_archived") is True and
             len(source_archive.get("entries", [])) == expected and
             manifest.get("raw_response_bytes_archived") is True and
             manifest.get("raw_response_archive_manifest") == archive_path.name and
             manifest.get("raw_response_archive_coverage") == {
                 "archived_sources": expected, "expected_sources": expected,
                 "all_sources_archived": True},
             "source_body_archive_declared_coverage_mismatch")
    source_by_key = {(s["league_code"], s["season_start_year"]): s
                     for s in sources}
    archive_entries = source_archive["entries"]
    archive_keys = [(e.get("league_code"), e.get("season_start_year"))
                    for e in archive_entries if isinstance(e, dict)]
    _require(len(archive_keys) == expected and len(set(archive_keys)) == expected
             and set(archive_keys) == set(source_by_key),
             "source_archive_entries_missing_or_duplicate")
    _require(all(e.get("source_sha256") == source_by_key[
                 (e["league_code"], e["season_start_year"])]["sha256"]
                 and e.get("source_url") == source_by_key[
                     (e["league_code"], e["season_start_year"])]["url"]
                 and e.get("verified_imported_rows") == source_by_key[
                     (e["league_code"], e["season_start_year"])]["records_imported"]
                 for e in archive_entries),
             "source_archive_metadata_disagrees_with_import_manifest")
    _require(source_archive.get("source_authenticated") is False
             and source_archive.get("publisher_time_authenticated") is False
             and source_archive.get("historical_prematch_availability_verified") is False
             and source_archive.get("production_ready") is False,
             "archive_cannot_assert_external_source_authentication")
    data_path = root / manifest["dataset"]
    _require(data_path.stat().st_size <= MAX_DATASET_BYTES,
             "xg_dataset_exceeds_safe_size")
    rows, unique_ids = [], set()
    with data_path.open("rb") as stream:
        for lineno, raw in enumerate(stream, 1):
            _require(lineno <= MAX_RECORDS, "xg_dataset_exceeds_safe_row_count")
            _require(raw.strip(), "empty_jsonl_row")
            row = json.loads(raw, object_pairs_hook=_unique)
            _require(isinstance(row, dict), "non_object_xg_row")
            identifier = row.get("source_match_id")
            league = row.get("league")
            year = row.get("season_start_year")
            _require(type(identifier) is str and identifier.strip() and
                     identifier not in unique_ids and
                     league in leagues.values() and year in years and type(year) is int,
                     "duplicate_or_out_of_scope_xg_row")
            unique_ids.add(identifier)
            rows.append(row)
    _require(rows, "empty_xg_dataset")
    total = len(rows)
    by_league = Counter(r["league"] for r in rows)
    by_season = Counter(str(r["season_start_year"]) for r in rows)
    _require(type(manifest.get("records_imported")) is int and
             manifest["records_imported"] == total and
             type(manifest.get("unique_source_match_ids")) is int and
             manifest["unique_source_match_ids"] == total and
             manifest.get("records_by_league") == dict(by_league) and
             manifest.get("records_by_season") == dict(by_season),
             "xg_manifest_counts_disagree_with_data_rows")
    by_source = Counter((r["league"], r["season_start_year"]) for r in rows)
    _require(all(type(s.get("records_imported")) is int and
                 s["records_imported"] == by_source[(s["league"], s["season_start_year"])]
                 for s in sources), "per_source_xg_count_mismatch")
    current = _read_json(root / "current_season_xg_audit.json")
    recent_year = years[-1]
    current_counts = Counter(r["league"] for r in rows
                             if r["season_start_year"] == recent_year)
    _require(isinstance(current, dict) and
             current.get("season_start_year") == recent_year and
             current.get("required_leagues") == leagues and
             current.get("records_by_league") == dict(current_counts) and
             current.get("new_total_rows") == total and
             current.get("historical_prematch_availability_verified") is False and
             current.get("provider_identity_authenticated") is False and
             current.get("production_ready") is False,
             "current_season_xg_snapshot_disagrees_with_archive")
    # Reparse each gzip source body; verify compressed/uncompressed SHA-256
    # and the date, sides, goals and two measured xG values of every row.
    integrity = verify_source_archive(root, sources, rows, require_all=True,
                                      expected_source_count=expected)
    _require(integrity.get("status") == "ALL_SOURCE_BODY_BYTES_VERIFIED" and
             integrity.get("verified_imported_rows") == total and
             integrity.get("source_authenticated") is False and
             integrity.get("historical_prematch_availability_verified") is False,
             "source_byte_replay_incomplete")
    return {
        "status": "LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY",
        "original_dataset_sha256": _digest(data_path),
        "xg_manifest_sha256": _digest(m_path),
        "source_archive_manifest_sha256": _digest(archive_path),
        "complete_source_bodies_verified": expected,
        "imported_rows_verified_against_source_bodies": total,
        "by_league": dict(sorted(by_league.items())),
        "by_season": dict(sorted(by_season.items())),
        "latest_year": recent_year,
        "latest_year_rows": sum(current_counts.values()),
        "source_identity_authenticated": False,
        "source_publication_time_authenticated": False,
        "historical_prematch_availability_verified": False,
        "untouched_forward_holdout_verified": False,
        "predictive_accuracy_validated": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.report.exists():
        print("REPORT_ALREADY_EXISTS", file=sys.stderr)
        return 2
    try:
        result = verify_local_xg(args.data_root)
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        result = {
            "status": "LOCAL_XG_ARCHIVE_INTEGRITY_BLOCKED",
            "issues": [type(exc).__name__ + ":" + str(exc)[:250]],
            "source_identity_authenticated": False,
            "historical_prematch_availability_verified": False,
            "predictive_accuracy_validated": False,
            "production_ready": False,
            "selection_recommendation": "NO_CALL",
        }
    try:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except OSError as exc:
        print("XG_INTEGRITY_REPORT_WRITE_FAILED:" + str(exc)[:100], file=sys.stderr)
        return 2
    print(json.dumps({k: result[k] for k in ("status", "production_ready")},
                     ensure_ascii=False))
    return 0 if result["status"] == "LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
