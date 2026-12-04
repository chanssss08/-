"""Real prospective M100 RESEARCH forecasts: ESPN fixtures × measured Understat xG.

This is a non-trading research bridge. ESPN and Understat identities are
declared, not independently authenticated. The historical Understat archive
does NOT retain the original match-level HTTP bytes from past seasons, so
strict historical source authenticity, publisher time and untouched OOS remain
unverified. Never turn this ledger into an official release-gate cohort.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timezone, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from historical_model import forecast_history
from market_validation.common import _instant
from scripts.import_understat_xg import norm_team, LEAGUES
from scripts.m100_prediction_archive import freeze, audit, digest
from scripts.understat_source_archive import verify_source_archive

ESPN_TO_XG = {
    "eng.1": "england_premier_league",
    "ger.1": "germany_bundesliga",
    "esp.1": "spain_la_liga",
    "ita.1": "italy_serie_a",
    "fra.1": "france_ligue_1",
}
SEASONS = (2025, 2026)
MAX_FREEZES = 100
MAX_INDEX_HOURS_OLD = 36
MAX_LAST_TEAM_XG_AGE_DAYS = 75


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key:" + key)
        result[key] = value
    return result


def _load(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=_unique)


def _now_utc():
    return datetime.now(timezone.utc)


def _validate_manifest(manifest, rows, *, expected_count=None, archive_verified=False):
    """Validate source declarations; byte-archive claims require the separate verifier."""
    if (isinstance(manifest, dict) and manifest.get("raw_response_bytes_archived") is True
            and archive_verified is not True):
        raise ValueError("raw_source_archive_must_be_verified_before_use")
    if (not isinstance(manifest, dict) or not isinstance(rows, list)
            or not rows or manifest.get("source_project") != "Understat"
            or type(manifest.get("raw_response_bytes_archived")) is not bool
            or manifest.get("records_imported") != len(rows)
            or not isinstance(manifest.get("sources"), list)
            or not isinstance(manifest.get("scope"), dict)):
        raise ValueError("historical_xg_source_manifest_unusable")
    if expected_count is not None and len(rows) != expected_count:
        raise ValueError("historical_xg_dataset_count_changed")
    sources, counts = {}, Counter()
    for item in manifest["sources"]:
        if not isinstance(item, dict) or item.get("status") != "imported":
            raise ValueError("unverified_or_missing_xg_source")
        league, season, code = item.get("league"), item.get("season_start_year"), item.get("league_code")
        key = (league, season)
        if (type(season) is not int or not isinstance(league, str)
                or code not in LEAGUES or LEAGUES[code] != league
                or item.get("url") != f"https://understat.com/getLeagueData/{code}/{season}"
                or not re.fullmatch("[a-f0-9]{64}", str(item.get("sha256", "")))
                or type(item.get("records_imported")) is not int
                or item["records_imported"] < 0 or key in sources):
            raise ValueError("invalid_or_duplicate_xg_source_receipt")
        sources[key] = item
    scope = manifest["scope"]
    seasons = scope.get("seasons_start_year")
    league_map = scope.get("leagues")
    if (not isinstance(seasons, list) or not seasons
            or any(type(year) is not int for year in seasons)
            or len(set(seasons)) != len(seasons)
            or not isinstance(league_map, dict) or not league_map
            or any(not isinstance(code, str) or LEAGUES.get(code) != league
                   for code, league in league_map.items())):
        raise ValueError("invalid_xg_manifest_scope")
    expected_sources = {(league, year) for league in league_map.values() for year in seasons}
    if set(sources) != expected_sources:
        raise ValueError("source_manifest_scope_mismatch")
    seen_ids, seen_fixtures = set(), set()
    selected = defaultdict(list)
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("malformed_xg_history_record")
        league, season = row.get("league"), row.get("season_start_year")
        source = sources.get((league, season))
        if not source:
            raise ValueError("xg_row_without_declarative_source")
        source_match_id, date_value = row.get("source_match_id"), row.get("date")
        if not isinstance(source_match_id, str) or not source_match_id:
            raise ValueError("missing_xg_match_id")
        try:
            day = date.fromisoformat(date_value)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid_historical_match_date") from exc
        if day.isoformat() != date_value or day.year not in (season, season + 1):
            raise ValueError("historical_match_date_does_not_match_season")
        if (row.get("source") != "Understat"
                or row.get("source_url") != f"https://understat.com/league/{source['league_code']}/{season}"
                or not isinstance(row.get("home_team"), str)
                or not isinstance(row.get("away_team"), str)
                or not isinstance(row.get("home_team_key"), str)
                or not isinstance(row.get("away_team_key"), str)):
            raise ValueError("invalid_historical_xg_origin_or_club_identity")
        home, away = norm_team(row["home_team"]), norm_team(row["away_team"])
        if (not home or not away or home == away
                or home != row["home_team_key"] or away != row["away_team_key"]):
            raise ValueError("invalid_historical_team_alias_or_same_team")
        stamp = _instant(row.get("fetched_at_utc"))
        if stamp is None or stamp.date() < day:
            raise ValueError("invalid_historical_xg_capture_time")
        if any(type(row.get(k)) not in (int, float) or not math.isfinite(row[k])
               or not 0 <= row[k] <= 20 for k in ("home_xg", "away_xg")):
            raise ValueError("invalid_real_measured_xg")
        sid = (league, source_match_id)
        fixture_key = (league, day, home, away)
        if sid in seen_ids or fixture_key in seen_fixtures:
            raise ValueError("duplicate_historical_fixture_or_source_match_id")
        seen_ids.add(sid)
        seen_fixtures.add(fixture_key)
        counts[(league, season)] += 1
        if season in SEASONS and league in ESPN_TO_XG.values():
            selected[league].append((day, stamp, {
                "match_id": "understat:" + source_match_id,
                "competition": league, "date": date_value,
                "home_team": home, "away_team": away,
                "home_xg": float(row["home_xg"]), "away_xg": float(row["away_xg"]),
                "completed": True, "available_at_utc": stamp.isoformat(),
                "source_url": source["url"], "source_body_sha256": source["sha256"],
            }))
    if (set(counts) != set(sources) or any(counts[key] != source["records_imported"]
                                           for key, source in sources.items())):
        raise ValueError("source_manifest_and_xg_archive_count_mismatch")
    return selected


def _eligible_input(fixture, prior, *, at_time, historical_source_raw_bytes_retained=False):
    """Bridge only EXACT normalized club identity and explicit prior measured xG."""
    if not isinstance(fixture, dict) or not isinstance(fixture.get("match_id"), str):
        raise ValueError("invalid_espn_fixture")
    parts = fixture["match_id"].split(":")
    if len(parts) != 3 or parts[0] != "espn" or not parts[2].isdigit():
        raise ValueError("invalid_espn_fixture_id")
    league = ESPN_TO_XG.get(parts[1])
    if league is None:
        return None, "LEAGUE_NOT_COVERED_BY_XG_ARCHIVE"
    kickoff = _instant(fixture.get("kickoff_utc"))
    home_meta, away_meta = fixture.get("home_team"), fixture.get("away_team")
    if (kickoff is None or kickoff <= at_time
            or not isinstance(home_meta, dict) or not isinstance(away_meta, dict)
            or not all(isinstance(team.get(k), str) and team[k].strip()
                       for team in (home_meta, away_meta) for k in ("id", "name"))
            or home_meta["id"] == away_meta["id"]):
        raise ValueError("malformed_or_started_espn_fixture")
    home, away = norm_team(home_meta["name"]), norm_team(away_meta["name"])
    if not home or not away or home == away:
        raise ValueError("conflicting_normalized_espn_club_identity")
    if not isinstance(fixture.get("observations"), list) or not fixture["observations"]:
        raise ValueError("no_evidence_for_espn_fixture")
    if any(not isinstance(obs, dict) or _instant(obs.get("retrieved_at_utc")) is None
           or _instant(obs["retrieved_at_utc"]) >= kickoff
           or not re.fullmatch("[a-f0-9]{64}", str(obs.get("raw_body_sha256", "")))
           for obs in fixture["observations"]):
        raise ValueError("invalid_fixture_source_receipt_or_prematch_timestamp")
    # Require both clubs appear in the current season. A promoted club's old
    # top-flight membership must not masquerade as a fresh current-season rate.
    current_teams = set()
    for d, stamp, r in prior.get(league, []):
        if d.year >= 2026 and stamp <= at_time and d < at_time.date():
            current_teams.update((r["home_team"], r["away_team"]))
    if home not in current_teams or away not in current_teams:
        return None, "INSUFFICIENT_DATA_CURRENT_SEASON_CLUB_IDENTITY"
    history = [r for d, stamp, r in prior.get(league, [])
               if d < at_time.date() and d < kickoff.date()
               and stamp <= at_time]
    home_dates = [d for d, stamp, r in prior.get(league, [])
                  if d < at_time.date() and stamp <= at_time
                  and (r["home_team"] == home or r["away_team"] == home)]
    away_dates = [d for d, stamp, r in prior.get(league, [])
                  if d < at_time.date() and stamp <= at_time
                  and (r["home_team"] == away or r["away_team"] == away)]
    if not home_dates or not away_dates:
        return None, "INSUFFICIENT_DATA_NO_PRIOR_CLUB_XG"
    if any((at_time.date()-max(days)).days > MAX_LAST_TEAM_XG_AGE_DAYS
           for days in (home_dates, away_dates)):
        return None, "STALE_REAL_MEASURED_TEAM_XG"
    target = {"match_id": fixture["match_id"], "competition": league,
              "home_team": home, "away_team": away,
              "kickoff_utc": kickoff.isoformat().replace("+00:00", "Z")}
    return {"target": target, "history": history,
            "market_policy": {
                "allowed_bookmakers": ["independent-archive-required", "second-source-required"],
                "max_quote_age_seconds": 86400,
                "min_bookmakers": 2,
            },
            "source_claims": [],
            "market_quotes": {"1x2": [], "asian_handicap": [], "totals": []},
            "research_source_notes": {
                "fixture_id": fixture["match_id"], "espn_home_team_name": home_meta["name"],
                "espn_home_team_id": home_meta["id"], "espn_away_team_name": away_meta["name"],
                "espn_away_team_id": away_meta["id"],
                "fixture_raw_observation_sha256": sorted(set(
                    o["raw_body_sha256"] for o in fixture["observations"])),
                "club_names_crosswalk_basis": "EXACT_EXPLICIT_NORMALIZATION_ONLY",
                "historical_source_raw_bytes_retained": historical_source_raw_bytes_retained is True,
                "historical_publication_time_authenticated": False,
                "independent_fixture_consensus_verified": False,
                "production_ready": False,
            }}, None


def run_prospective_research(index, manifest, rows, *, archive_root,
                             model_commit_sha, at_time=None, freeze_fn=freeze,
                             archive_verified=False, source_archive_status=None):
    now = _instant(at_time) if isinstance(at_time, str) else (
        at_time.astimezone(timezone.utc) if isinstance(at_time, datetime)
        and at_time.tzinfo is not None else _now_utc())
    if (index.get("status") not in ("ALL_REQUESTED_SNAPSHOTS_CAPTURED_RESEARCH_ONLY",
                                     "PARTIAL_CAPTURE_WITH_EXPLICIT_ERRORS")
            or index.get("production_ready") is not False
            or index.get("forecast_count") != 0
            or index.get("verified_prematch_fixture_consensus") is not False
            or not isinstance(index.get("fixtures"), list)
            or not isinstance(index.get("source_captures"), list)
            or not re.fullmatch("[0-9a-f]{40}", str(model_commit_sha))
            or now is None):
        raise ValueError("invalid_unauthenticated_fixture_index_or_commit")
    collection_time = _instant(index.get("collection_started_utc"))
    if (collection_time is None or collection_time > now
            or (now - collection_time).total_seconds() > MAX_INDEX_HOURS_OLD * 3600):
        raise ValueError("stale_or_postdated_external_fixture_index")
    if len(index["fixtures"]) > MAX_FREEZES:
        raise ValueError("unsafe_oversized_fixture_batch")
    if manifest.get("raw_response_bytes_archived") is not archive_verified:
        raise ValueError("source_archive_manifest_flag_mismatch")
    histories = _validate_manifest(manifest, rows, archive_verified=archive_verified)
    candidates, used, skipped = [], set(), Counter()
    results = []
    for fixture in index["fixtures"]:
        mid = fixture.get("match_id") if isinstance(fixture, dict) else None
        if not isinstance(mid, str) or mid in used:
            raise ValueError("duplicate_or_missing_upcoming_fixture_id")
        used.add(mid)
        report = {"match_id": mid, "espn_kickoff_utc": fixture.get("kickoff_utc"),
                  "status": "NOT_FROZEN", "direction": "NO_CALL",
                  "production_ready": False}
        try:
            envelope, reason = _eligible_input(
                fixture, histories, at_time=now,
                historical_source_raw_bytes_retained=archive_verified)
            if reason:
                report["reason"] = reason
            else:
                preliminary = forecast_history(
                    envelope["target"], envelope["history"],
                    analysis_at_utc=now.isoformat())
                if preliminary["status"] != "RESEARCH_FORECAST":
                    report["reason"] = "INSUFFICIENT_OR_INVALID_MEASURED_XG"
                    report["model_issues"] = preliminary.get("issues", [])[:8]
                else:
                    folder = freeze_fn(envelope, archive_root, model_commit_sha=model_commit_sha)
                    # Production provenance is still blocked regardless of local
                    # reproducibility or success of single-source xG calculation.
                    check = audit(folder) if freeze_fn is freeze else {
                        "status": "STRUCTURE_PASS_WITH_TRUST_LIMITATION",
                        "issues": []}
                    if check["issues"]:
                        raise ValueError("frozen_prediction_source_archive_audit_failed")
                    hash_manifest = hashlib.sha256(
                        (Path(folder) / "manifest.json").read_bytes()).hexdigest() if freeze_fn is freeze else None
                    report.update(
                        status="FROZEN_UNAUTHENTICATED_RESEARCH_ONLY",
                        research_archive=str(Path(folder).relative_to(archive_root).as_posix()),
                        manifest_sha256=hash_manifest,
                        historical_measured_xg_rows=len(envelope["history"]),
                        latest_history_date=preliminary["history_latest_dates"]["league"],
                        historical_xg_original_bytes_verified=archive_verified is True,
                        real_forecast_frozen=True,
                        reason=None,
                    )
                    candidates.append(mid)
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
            report["reason"] = "RESEARCH_FREEZE_BLOCKED"
            report["error"] = str(exc)[:240]
        skipped[report.get("reason") or "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"] += 1
        results.append(report)
    return {
        "status": "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION",
        "source_index_collection_started_utc": index["collection_started_utc"],
        "analysis_run_started_at_utc": now.isoformat(),
        "model_commit_sha_declared": model_commit_sha,
        "planned_fixtures_observed": len(index["fixtures"]),
        "frozen_research_forecasts": len(candidates),
        "not_frozen_count": len(index["fixtures"]) - len(candidates),
        "reason_counts": dict(sorted(skipped.items())),
        "fixtures": results,
        "research_model_scope": "m100_historical_xg_research",
        "source_dataset": "real_understat_measured_xg_declared_archive",
        "historical_source_original_raw_bytes_archived": archive_verified is True,
        "historical_source_archive_audit": source_archive_status or {
            "status": "NOT_CHECKED", "archived_source_count": 0,
            "source_count": len(manifest.get("sources", [])) if isinstance(manifest, dict) else 0,
            "all_sources_archived": False, "production_ready": False,
        },
        "external_fixture_source_authenticated": False,
        "predictive_model_calibrated_on_independent_holdout": False,
        "bookmaker_two_way_odds_authenticated": False,
        "predeclared_untouched_cohort": False,
        "auto_scored_matches": 0,
        "production_ready": False,
        "m100_release_gate_remains_closed": True,
        "note": "Research freezes are real code executions on real historical xG observations before future kickoff. Archived response-body bytes, when complete, are checked against the imported rows; this still does NOT authenticate the publisher, source clock, historical availability or untouched OOS. Missing top-flight xG coverage is reported rather than filled with league means or invented team xG; starting lineups are excluded.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--model-commit-sha", required=True)
    args = parser.parse_args(argv)
    try:
        if args.output_dir.exists():
            raise ValueError("output directory already exists")
        index = _load(args.fixtures)
        manifest = _load(args.manifest)
        with args.history.open("rb") as history_file:
            raw = history_file.read()
        data = [json.loads(line, object_pairs_hook=_unique)
                for line in raw.splitlines() if line.strip()]
        archive_root = args.output_dir / "freezes"
        scope = manifest.get("scope", {})
        seasons = scope.get("seasons_start_year", []) if isinstance(scope, dict) else []
        leagues = scope.get("leagues", {}) if isinstance(scope, dict) else {}
        expected_sources = (len(seasons) * len(leagues)
                            if isinstance(seasons, list) and isinstance(leagues, dict)
                            and seasons and leagues else len(manifest.get("sources", [])))
        source_archive_status = verify_source_archive(
            args.manifest.parent, manifest.get("sources", []), data,
            require_all=manifest.get("raw_response_bytes_archived") is True,
            expected_source_count=expected_sources)
        archive_verified = source_archive_status.get("all_sources_archived") is True
        if manifest.get("raw_response_bytes_archived") is not archive_verified:
            raise ValueError("source_archive_manifest_flag_mismatch")
        report = run_prospective_research(
            index, manifest, data, archive_root=archive_root,
            model_commit_sha=args.model_commit_sha,
            archive_verified=archive_verified,
            source_archive_status=source_archive_status)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        report["historical_xg_archive_jsonl_sha256"] = hashlib.sha256(raw).hexdigest()
        report["fixture_index_sha256"] = hashlib.sha256(args.fixtures.read_bytes()).hexdigest()
        report["manifest_sha256"] = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
        report["github_run_id"] = os.getenv("GITHUB_RUN_ID")
        (args.output_dir / "frozen_research_index.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({
            "status": report["status"], "observed": report["planned_fixtures_observed"],
            "frozen": report["frozen_research_forecasts"],
            "reasons": report["reason_counts"],
            "production_ready": False,
        }))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print(json.dumps({"status": "FORWARD_RESEARCH_FREEZE_FAILED",
                          "error": str(exc)[:280]}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
