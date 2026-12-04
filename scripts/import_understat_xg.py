#!/usr/bin/env python3
"""Import historical match-level xG from Understat into a separately sourced JSONL archive.

This importer never fills missing xG with goals or averages. It writes only source
records with valid match date, teams, goals and finite non-negative xG values.
The archive is joined to the results dataset by league/date/home/away in a later
explicit matching step; raw source IDs and provenance are retained.
"""
from __future__ import annotations
import gzip
import hashlib
import json
import math
import re
import time
import unicodedata
import urllib.error
import urllib.request
import http.cookiejar
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.current_season_xg_gate import audit_current_season
from scripts.understat_source_archive import merge_source_bodies

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "matches"
DEST = OUT / "understat_xg_2018_2026.jsonl"
MANIFEST = OUT / "understat_xg_manifest.json"
LEAGUES = {
    "EPL": "england_premier_league",
    "La_Liga": "spain_la_liga",
    "Bundesliga": "germany_bundesliga",
    "Serie_A": "italy_serie_a",
    "Ligue_1": "france_ligue_1",
}
SEASONS = list(range(2018, 2027))  # Includes current 2026-27 season; legacy dataset filename stays stable.
BASE = "https://understat.com/getLeagueData"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; M99FootballData/1.0)",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://understat.com/",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}

# Understat's AJAX endpoint may require a first-party cookie established by the site.
_COOKIE_JAR = http.cookiejar.CookieJar()
_OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_COOKIE_JAR))
_SESSION_INITIALIZED = False

def fetch_json(url: str):
    global _SESSION_INITIALIZED
    if not _SESSION_INITIALIZED:
        landing = urllib.request.Request("https://understat.com/", headers={
            "User-Agent": HEADERS["User-Agent"],
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        with _OPENER.open(landing, timeout=45) as response:
            response.read(1024)
        _SESSION_INITIALIZED = True
    req = urllib.request.Request(url, headers=HEADERS)
    with _OPENER.open(req, timeout=45) as response:
        raw = response.read()
        content_type = response.headers.get("Content-Type", "")
    if not raw:
        raise ValueError(f"empty response from {url}")
    # urllib does not consistently decompress Content-Encoding: gzip. Understat's
    # endpoint has returned gzip bytes even when the response header is absent or
    # inconsistent, so detect the gzip magic bytes before UTF-8/JSON decoding.
    if raw.startswith(bytes((0x1f, 0x8b))):
        try:
            raw = gzip.decompress(raw)
        except OSError as exc:
            raise ValueError(f"invalid gzip response from {url}: {exc}") from exc
    # Cloudflare sometimes returns a 200 HTML challenge page instead of JSON.
    if b"<html" in raw[:2048].lower() or b"<!doctype html" in raw[:2048].lower():
        excerpt = re.sub(rb"\s+", b" ", raw[:300]).decode("utf-8", "replace")
        raise ValueError(f"non-JSON HTML response (content-type={content_type!r}): {excerpt}")
    return raw

def norm_team(value) -> str:
    value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    # Remove common archive-specific club prefixes/suffixes before alias lookup.
    value = re.sub(r"\b(fc|cf|afc|sc|ssc|as|ac|rcd|rc|vfl|sv|sco|calcio|football club)\b", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    aliases = {
        "man city": "manchester city", "man utd": "manchester united",
        "manchester utd": "manchester united", "tottenham": "tottenham hotspur",
        "spurs": "tottenham hotspur", "wolves": "wolverhampton wanderers",
        "bayern munich": "bayern munchen", "borussia monchengladbach": "monchengladbach",
        "m gladbach": "monchengladbach", "ath madrid": "atletico madrid",
        "atletico de madrid": "atletico madrid", "athletic bilbao": "athletic bilbao",
        "athletic club": "athletic bilbao", "inter": "internazionale",
        "inter milan": "internazionale", "paris sg": "paris saint germain",
        "psg": "paris saint germain", "real betis balompie": "real betis",
        "brighton": "brighton and hove albion", "west ham": "west ham united",
        "newcastle": "newcastle united", "leicester": "leicester city",
        "1899 hoffenheim": "hoffenheim", "tsg hoffenheim": "hoffenheim",
        "fc heidenheim": "heidenheim", "st pauli": "st pauli",
        "fc cologne": "koln", "1 fc koln": "koln", "koln": "koln",
        "deportivo alaves": "alaves", "alaves": "alaves",
        "real valladolid": "valladolid", "real valladolid cf": "valladolid",
        "rc celta de vigo": "celta vigo", "celta vigo": "celta vigo",
        "fc barcelona": "barcelona", "barcelona": "barcelona",
        "club atletico de madrid": "atletico madrid", "atletico madrid": "atletico madrid",
        # Verified common archive aliases; fixture matching still requires exact league/date/home-away order.
        "saint etienne": "st etienne", "as saint etienne": "st etienne",
        "spal 2013": "spal", "spal": "spal",
        "cardiff": "cardiff city", "cardiff city": "cardiff city",
        "freiburg": "freiburg", "sc freiburg": "freiburg",
        "nuernberg": "nurnberg", "nurnberg": "nurnberg",
        "mainz 05": "mainz", "fsv mainz 05": "mainz", "mainz": "mainz",
        "stade brestois 29": "brest", "brest": "brest",
        "aj auxerre": "auxerre", "auxerre": "auxerre",
        "sd eibar": "eibar", "eibar": "eibar",
        "espanyol barcelona": "espanyol", "rcd espanyol": "espanyol", "espanyol": "espanyol",
        "internazionale milano": "internazionale", "internazionale": "internazionale",
        "olympique lyonnais": "lyon", "lyon": "lyon",
        "lille osc": "lille", "lille": "lille",
        "borussia m gladbach": "monchengladbach", "monchengladbach": "monchengladbach",
        "bayer 04 leverkusen": "bayer leverkusen", "bayer leverkusen": "bayer leverkusen",
        "nimes olympique": "nimes", "nimes": "nimes",
        "montpellier hsc": "montpellier", "montpellier": "montpellier",
        "olympique de marseille": "marseille", "marseille": "marseille",
        "paris saint germain": "paris saint germain",
        "1 fsv mainz 05": "mainz", "1 union berlin": "union berlin", "union berlin": "union berlin",
        "internazionale milano": "internazionale", "inter milan": "internazionale",
        "roma": "roma", "as roma": "roma",
        "dijon fco": "dijon", "dijon": "dijon", "ogc nice": "nice", "nice": "nice",
        "girondins de bordeaux": "bordeaux", "girondins bordeaux": "bordeaux", "bordeaux": "bordeaux",
        "bor monchengladbach": "monchengladbach", "borussia monchengladbach": "monchengladbach",
        "fortuna duesseldorf": "dusseldorf", "dusseldorf": "dusseldorf",
        "hellas verona": "verona", "verona": "verona", "us sassuolo": "sassuolo", "sassuolo": "sassuolo",
        "stade de reims": "reims", "reims": "reims", "cd alaves": "alaves", "deportivo alaves": "alaves",
        "espanyol de barcelona": "espanyol", "ud las palmas": "las palmas", "las palmas": "las palmas",
        "rayo vallecano de madrid": "rayo vallecano", "ca osasuna": "osasuna", "osasuna": "osasuna",
        "real betis balompie": "real betis", "real betis": "real betis",
        "athletic bilbao": "athletic bilbao", "athletic club": "athletic bilbao",
        "ipswich town": "ipswich", "ipswich": "ipswich", "leeds united": "leeds", "leeds": "leeds",
        "parma calcio 1913": "parma", "parma 1913": "parma", "parma": "parma",
        "spal 2013 ferrara": "spal", "spal 2013": "spal", "spal": "spal",
        "hertha bsc": "hertha berlin", "hertha berlin": "hertha berlin",
        "stade rennais 1901": "rennes", "stade rennais": "rennes", "rennes": "rennes",
        "lazio roma": "lazio", "ss lazio": "lazio", "lazio": "lazio",
        "fc nantes": "nantes", "nantes": "nantes",
        "acf fiorentina": "fiorentina", "fiorentina": "fiorentina",
        "uc sampdoria": "sampdoria", "sampdoria": "sampdoria",
        "1 heidenheim 1846": "heidenheim", "heidenheim": "heidenheim",
        "olympique marseille": "marseille",
        "rb leipzig": "rasenballsport leipzig", "rasenballsport leipzig": "rasenballsport leipzig",
        "cd leganes": "leganes", "leganes": "leganes",
        "real sociedad de futbol": "real sociedad", "real sociedad": "real sociedad",
        "ac monza": "monza", "monza": "monza",
        "us salernitana 1919": "salernitana", "salernitana": "salernitana",
        "genoa cfc": "genoa", "genoa": "genoa",
        "levante ud": "levante", "levante": "levante",
        "clermont foot 63": "clermont foot", "clermont foot": "clermont foot",
        "tsg 1899 hoffenheim": "hoffenheim", "hoffenheim": "hoffenheim",
        "st pauli 1910": "st pauli",
        "cologne": "koln", "bochum 1848": "bochum", "paderborn 07": "paderborn",
        "spvgg greuther furth 1903": "greuther furth", "greuther fuerth": "greuther furth",
        "greuther furth": "greuther furth", "luton": "luton town", "huddersfield": "huddersfield town",
        "norwich": "norwich city", "celta": "celta vigo", "celta de vigo": "celta vigo",
        "strasbourg alsace": "strasbourg", "racing club de lens": "lens", "lens": "lens",
        "estac troyes": "troyes", "troyes": "troyes", "bologna 1909": "bologna",
        "us cremonese": "cremonese", "cremonese": "cremonese", "atalanta bc": "atalanta",
        "fortuna dusseldorf": "dusseldorf", "werder bremen": "werder bremen",
        "1 nurnberg": "nurnberg", "nurnberg": "nurnberg", "bochum": "bochum",
        "paderborn": "paderborn", "union berlin": "union berlin", "bayern munchen": "bayern munchen",
        "real madrid": "real madrid", "ud almeria": "almeria", "almeria": "almeria",
        # Conservative exact-name aliases seen in the unmatched fixture audit.
        "us lecce": "lecce", "como 1907": "como", "pisa 1909": "pisa",
        "vfb stuttgart": "stuttgart", "1 koln": "koln",
        "sm caen": "caen", "ea guingamp": "guingamp",
        "darmstadt 98": "darmstadt", "chievo verona": "chievo",
    }
    return aliases.get(value, value)

def as_float(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and x >= 0 else None

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # Reuse already imported historical seasons unchanged. Fetching 40 completed
    # seasons every week would churn their retrieval timestamps and Git history.
    # Refuse partial/malformed previous archives rather than silently rebuilding.
    previous_manifest = {}
    previous_rows = []
    if DEST.exists() or MANIFEST.exists():
        if not DEST.exists() or not MANIFEST.exists():
            raise SystemExit("Historical archive and manifest must both exist")
        previous_manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        with DEST.open(encoding="utf-8") as previous_file:
            previous_rows = [json.loads(line) for line in previous_file if line.strip()]
        previous_sources = {
            (x.get("league"), x.get("season_start_year")): x
            for x in previous_manifest.get("sources", [])
            if x.get("status") == "imported" and x.get("season_start_year") in range(2018, 2026)
        }
        required_old = {(league, year) for league in LEAGUES.values() for year in range(2018, 2026)}
        if (previous_manifest.get("dataset") != DEST.name
                or previous_manifest.get("records_imported") != len(previous_rows)
                or set(previous_sources) != required_old
                or not all(isinstance(r, dict) and type(r.get("season_start_year")) is int
                           and 2018 <= r["season_start_year"] <= 2026 for r in previous_rows)):
            raise SystemExit("Historical archive malformed or incomplete; refusing auto-refresh")
    # Preserve old row receipt timestamps; only live 2026-27 data is reacquired.
    records = [r for r in previous_rows if r["season_start_year"] < 2026]
    sources = [x for x in previous_manifest.get("sources", [])
               if x.get("season_start_year") in range(2018, 2026)]
    skipped = []
    captured_bodies = []
    for league_code, league_name in LEAGUES.items():
        for season in SEASONS:
            if season < 2026 and previous_manifest:
                continue
            url = f"{BASE}/{league_code}/{season}"
            try:
                raw = fetch_json(url)
                payload = json.loads(raw.decode("utf-8"))
                dates = payload.get("dates") or payload.get("datesData")
                if not isinstance(dates, list):
                    raise ValueError(f"response missing dates[]/datesData[]; keys={sorted(payload.keys())}")
                added = 0
                for item in dates:
                    if not isinstance(item, dict) or not item.get("isResult"):
                        continue
                    home = item.get("h") or {}
                    away = item.get("a") or {}
                    goals = item.get("goals") or {}
                    xg = item.get("xG") or {}
                    date_raw = item.get("datetime") or item.get("date") or ""
                    date = str(date_raw)[:10]
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
                        skipped.append({"league": league_name, "season": season, "source_id": item.get("id"), "reason": "invalid_date"})
                        continue
                    try:
                        datetime.strptime(date, "%Y-%m-%d")
                    except ValueError:
                        skipped.append({"league": league_name, "season": season, "source_id": item.get("id"), "reason": "invalid_date"})
                        continue
                    home_name, away_name = home.get("title"), away.get("title")
                    hg, ag = goals.get("h"), goals.get("a")
                    hxg, axg = as_float(xg.get("h")), as_float(xg.get("a"))
                    if not home_name or not away_name or hxg is None or axg is None:
                        skipped.append({"league": league_name, "season": season, "source_id": item.get("id"), "reason": "missing_team_or_xg"})
                        continue
                    try:
                        hg, ag = int(hg), int(ag)
                        if hg < 0 or ag < 0:
                            raise ValueError()
                    except (TypeError, ValueError):
                        skipped.append({"league": league_name, "season": season, "source_id": item.get("id"), "reason": "invalid_goals"})
                        continue
                    records.append({
                        "source": "Understat",
                        "source_url": f"https://understat.com/league/{league_code}/{season}",
                        "source_match_id": str(item.get("id") or ""),
                        "league": league_name,
                        "season_start_year": season,
                        "date": date,
                        "home_team": str(home_name),
                        "away_team": str(away_name),
                        "home_team_key": norm_team(home_name),
                        "away_team_key": norm_team(away_name),
                        "home_goals": hg,
                        "away_goals": ag,
                        "home_xg": round(hxg, 6),
                        "away_xg": round(axg, 6),
                        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
                    })
                    added += 1
                source_entry = {
                    "league_code": league_code, "league": league_name, "season_start_year": season,
                    "url": url, "sha256": hashlib.sha256(raw).hexdigest(),
                    "source_bytes": len(raw), "records_imported": added, "status": "imported",
                }
                sources.append(source_entry)
                captured_bodies.append((source_entry, raw))
            except Exception as exc:
                skipped.append({"league": league_name, "season": season, "reason": "source_fetch_or_parse_error", "detail": str(exc)[:300]})
            time.sleep(0.25)

    # Repeated IDs are a data quality failure, not an excuse to choose a
    # preferred row after seeing the results.
    unique = {}
    for row in records:
        key = (row["league"], row["season_start_year"], row["source_match_id"])
        if key in unique:
            raise SystemExit("Duplicate source fixture ID; preserved archive not overwritten: " + str(key))
        unique[key] = row
    records = sorted(unique.values(), key=lambda r: (r["date"], r["league"], r["home_team"], r["away_team"]))
    # Fail closed before overwriting the established archive. Historical
    # seasons may not silently lose records when a provider request fails.
    previous_archive_rows = 0
    if DEST.exists():
        with DEST.open(encoding="utf-8") as old_archive:
            previous_archive_rows = sum(bool(line.strip()) for line in old_archive)
    current_audit = audit_current_season(
        records, sources, season=2026, leagues=LEAGUES,
        previous_archive_rows=previous_archive_rows)
    if not current_audit["eligible"]:
        raise SystemExit("Current 2026-27 Understat xG capture blocked: "
                         + json.dumps(current_audit["issues"], ensure_ascii=False))
    earlier = {
        (row.get("league"), row.get("season_start_year")): row.get("records_imported")
        for row in previous_manifest.get("sources", [])
        if row.get("status") == "imported"
    }
    newer = {
        (row.get("league"), row.get("season_start_year")): row.get("records_imported")
        for row in sources if row.get("status") == "imported"
    }
    regressions = sorted(f"{league}:{season}" for (league, season), count in earlier.items()
                         if not isinstance(count, int) or newer.get((league, season), -1) < count)
    if regressions:
        raise SystemExit("Historical xG coverage regression; archive unchanged: "
                         + ", ".join(regressions))
    # Preserve the exact uncompressed JSON response bytes used by the importer.
    # Historical source bodies are added by a separate guarded backfill workflow.
    source_archive = merge_source_bodies(
        OUT, sources, records, captured_bodies,
        expected_source_count=len(LEAGUES) * len(SEASONS))
    with DEST.open("w", encoding="utf-8", newline="\n") as f:
        for row in records:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    manifest = {
        "dataset": DEST.name,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_project": "Understat",
        "source_note": "Unofficial public website endpoint; availability and terms may change. No missing xG is imputed. Fetch time is NOT a historical pre-match availability attestation.",
        "legacy_filename_retained_for_compatibility": True,
        "latest_season_covered": "2026-27",
        "raw_response_bytes_archived": source_archive["all_sources_archived"],
        "raw_response_archive_manifest": "understat_source_archive_manifest.json" if source_archive["entries"] else None,
        "raw_response_archive_coverage": {
            "archived_sources": source_archive["archived_source_count"],
            "expected_sources": source_archive["expected_source_count"],
            "all_sources_archived": source_archive["all_sources_archived"],
        },
        "historical_records_reused_without_rewriting": bool(previous_manifest),
        "previous_historical_skipped_count": previous_manifest.get("skipped_count"),
        "scope": {"seasons_start_year": SEASONS, "leagues": LEAGUES},
        "records_imported": len(records),
        "unique_source_match_ids": len({(r["league"], r["season_start_year"], r["source_match_id"]) for r in records}),
        "leagues_present": sorted({r["league"] for r in records}),
        "seasons_present": sorted({r["season_start_year"] for r in records}),
        "records_by_league": {name: sum(r["league"] == name for r in records) for name in LEAGUES.values()},
        "records_by_season": {str(year): sum(r["season_start_year"] == year for r in records) for year in SEASONS},
        "sources": sources,
        "skipped_count": len(skipped),
        "skipped_reasons": {reason: sum(x["reason"] == reason for x in skipped) for reason in sorted({x["reason"] for x in skipped})},
        "skipped_sample": skipped[:50],
        "status": "IMPORTED_WITH_GAPS" if skipped or not records else "IMPORTED",
    }
    # Measure join coverage against the existing results archive without mutating it.
    results_path = OUT / "openfootball_2018_2025.jsonl"
    join_audit = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "results_dataset": results_path.name,
        "xg_dataset": DEST.name,
        "results_checked": 0,
        "xg_records": len(records),
        "exact_fixture_key_matches": 0,
        "matched_result_coverage": 0.0,
        "unmatched_xg_sample": [],
        "unmatched_result_sample": [],
        "coverage_by_league": {},
        "coverage_by_season": {},
        "duplicate_result_fixture_keys": 0,
        "duplicate_xg_fixture_keys": 0,
        "ambiguous_matched_fixture_keys": 0,
        "status": "NO_RESULTS_DATASET",
    }
    if results_path.exists():
        result_keys = {}
        with results_path.open(encoding="utf-8") as source_file:
            for line in source_file:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                key = (row.get("league"), str(row.get("date", ""))[:10],
                       norm_team(row.get("home_team")), norm_team(row.get("away_team")))
                result_keys.setdefault(key, []).append(row.get("match_id"))
                join_audit["results_checked"] += 1
        xg_keys = {}
        for row in records:
            key = (row["league"], row["date"], row["home_team_key"], row["away_team_key"])
            xg_keys.setdefault(key, []).append(row["source_match_id"])
        matched = set(result_keys) & set(xg_keys)
        join_audit["exact_fixture_key_matches"] = sum(min(len(result_keys[k]), len(xg_keys[k])) for k in matched)
        join_audit["matched_result_coverage"] = round(join_audit["exact_fixture_key_matches"] / join_audit["results_checked"], 6) if join_audit["results_checked"] else 0.0
        join_audit["duplicate_result_fixture_keys"] = sum(1 for values in result_keys.values() if len(values) > 1)
        join_audit["duplicate_xg_fixture_keys"] = sum(1 for values in xg_keys.values() if len(values) > 1)
        join_audit["ambiguous_matched_fixture_keys"] = sum(1 for k in matched if len(result_keys[k]) != 1 or len(xg_keys[k]) != 1)

        # Diagnose likely date-offset discrepancies without silently joining them.
        # Candidate matches must have identical league/home/away identity, dates
        # within one day, and a one-to-one unique pairing on both sides.
        from datetime import date, timedelta
        result_by_identity = {}
        xg_by_identity = {}
        for key, ids in result_keys.items():
            result_by_identity.setdefault((key[0], key[2], key[3]), []).append((key, ids))
        for key, ids in xg_keys.items():
            xg_by_identity.setdefault((key[0], key[2], key[3]), []).append((key, ids))
        offset_candidates = []
        ambiguous_offset_candidates = []
        for identity in sorted(set(result_by_identity) & set(xg_by_identity)):
            left = result_by_identity[identity]
            right = xg_by_identity[identity]
            for result_key, result_ids in left:
                try:
                    result_date = date.fromisoformat(result_key[1][:10])
                except ValueError:
                    continue
                possible = []
                for xg_key, xg_ids in right:
                    try:
                        delta = (date.fromisoformat(xg_key[1][:10]) - result_date).days
                    except ValueError:
                        continue
                    if delta != 0 and abs(delta) <= 1:
                        possible.append((xg_key, xg_ids, delta))
                if len(possible) == 1 and len(result_ids) == 1 and len(possible[0][1]) == 1 and len(left) == 1 and len(right) == 1:
                    xg_key, xg_ids, delta = possible[0]
                    offset_candidates.append({
                        "league": identity[0], "home_team": identity[1], "away_team": identity[2],
                        "results_date": result_key[1], "xg_date": xg_key[1], "date_offset_days": delta,
                        "result_match_ids": result_ids, "xg_source_match_ids": xg_ids,
                        "status": "CANDIDATE_ONLY_NOT_JOINED"
                    })
                elif possible:
                    ambiguous_offset_candidates.append({
                        "league": identity[0], "home_team": identity[1], "away_team": identity[2],
                        "results_date": result_key[1], "candidate_count": len(possible),
                        "status": "AMBIGUOUS_NOT_JOINED"
                    })
        join_audit["date_offset_diagnostics"] = {
            "window_days": 1,
            "unique_one_to_one_candidates": len(offset_candidates),
            "ambiguous_candidates": len(ambiguous_offset_candidates),
            "offset_distribution_days": {
                str(delta): sum(item["date_offset_days"] == delta for item in offset_candidates)
                for delta in (-1, 1)
            },
            "candidates_sample": offset_candidates[:100],
            "ambiguous_sample": ambiguous_offset_candidates[:50],
            "policy": "Diagnostic only: offset candidates are never counted as exact joins or automatically merged."
        }
        for league in sorted({k[0] for k in result_keys} | {k[0] for k in xg_keys}):
            league_results = sum(len(v) for k, v in result_keys.items() if k[0] == league)
            league_matches = sum(min(len(result_keys[k]), len(xg_keys[k])) for k in matched if k[0] == league)
            join_audit["coverage_by_league"][league] = {
                "results": league_results,
                "xg_records": sum(len(v) for k, v in xg_keys.items() if k[0] == league),
                "exact_matches": league_matches,
                "coverage": round(league_matches / league_results, 6) if league_results else 0.0,
            }
        for season in sorted({k[1][:4] for k in result_keys if len(k[1]) >= 4} | {k[1][:4] for k in xg_keys if len(k[1]) >= 4}):
            season_results = sum(len(v) for k, v in result_keys.items() if k[1][:4] == season)
            season_matches = sum(min(len(result_keys[k]), len(xg_keys[k])) for k in matched if k[1][:4] == season)
            join_audit["coverage_by_season"][season] = {
                "results": season_results,
                "xg_records": sum(len(v) for k, v in xg_keys.items() if k[1][:4] == season),
                "exact_matches": season_matches,
                "coverage": round(season_matches / season_results, 6) if season_results else 0.0,
            }
        join_audit["unmatched_xg_sample"] = [
            {"league": k[0], "date": k[1], "home_team": k[2], "away_team": k[3]}
            for k in list(xg_keys.keys() - result_keys.keys())[:30]
        ]
        join_audit["unmatched_result_sample"] = [
            {"league": k[0], "date": k[1], "home_team": k[2], "away_team": k[3]}
            for k in list(result_keys.keys() - xg_keys.keys())[:30]
        ]
        join_audit["status"] = "JOIN_COVERAGE_MEASURED"
    (OUT / "understat_xg_join_audit.json").write_text(
        json.dumps(join_audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    manifest["join_audit"] = {
        "file": "understat_xg_join_audit.json",
        "exact_fixture_key_matches": join_audit["exact_fixture_key_matches"],
        "matched_result_coverage": join_audit["matched_result_coverage"],
        "status": join_audit["status"],
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "current_season_xg_audit.json").write_text(json.dumps(current_audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("records_imported", "leagues_present", "seasons_present", "records_by_league", "skipped_count", "skipped_reasons", "skipped_sample", "sources", "status")}, ensure_ascii=False))
    if not records:
        raise SystemExit("No valid xG records imported; refusing to report success")

if __name__ == "__main__":
    main()
