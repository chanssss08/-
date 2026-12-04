#!/usr/bin/env python3
"""Import completed historical match results from OpenFootball football.json.

Outputs normalized JSONL plus team/league/season coverage and source checksums.
Only final scores are imported; fixtures without a full-time score are excluded.
"""
from __future__ import annotations
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "matches"
SEASONS = ["2018-19", "2019-20", "2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]
LEAGUES = {
    "england_premier_league": "en.1",
    "germany_bundesliga": "de.1",
    "spain_la_liga": "es.1",
    "italy_serie_a": "it.1",
    "france_ligue_1": "fr.1",
}
BASE = os.environ.get("OPENFOOTBALL_BASE_URL", "https://raw.githubusercontent.com/openfootball/football.json/master")
USER_AGENT = "M99.7-historical-data-import/1.0"
TIMEOUT = 30

def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read()

def normalize_source_date(season: str, league: str, source_date: str) -> str:
    """Correct the known July-2019 year typo for resumed 2019-20 Premier League fixtures."""
    if (
        season == "2019-20"
        and league == "england_premier_league"
        and len(source_date) == 10
        and source_date.startswith("2019-07-")
    ):
        return "2020" + source_date[4:]
    return source_date

def normalize_team_for_score_join(name: str) -> str:
    """Conservative normalization used only to look up a missing score in a second source."""
    import re
    import unicodedata
    value = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    value = " ".join(token for token in value.split() if token not in {"fc", "afc", "cf", "the", "club", "osc", "hsc", "fco", "ud", "sc", "cfc", "ac", "as", "ogc", "rc", "rcd", "ca", "sm", "sco", "bsc", "vfb", "vfl", "tsg", "rb", "fsv", "ssc", "us", "acf", "sd", "cd", "bc", "ss", "calcio", "1907", "1913", "1", "1899", "96", "05", "04", "1846"})
    aliases = {
        "man city": "manchester city", "man utd": "manchester united", "man united": "manchester united",
        "spurs": "tottenham hotspur", "wolves": "wolverhampton wanderers",
        "bayern munich": "bayern munchen", "m gladbach": "borussia monchengladbach",
        "dortmund": "borussia dortmund", "leverkusen": "bayer leverkusen",
        "ath madrid": "atletico madrid", "atletico de madrid": "atletico madrid",
        "ath bilbao": "athletic bilbao", "athletic club": "athletic bilbao",
        "sociedad": "real sociedad", "celta": "celta vigo", "alaves": "deportivo alaves",
        "inter": "internazionale", "milan": "ac milan", "roma": "as roma",
        "paris sg": "paris saint germain", "psg": "paris saint germain",
        "marseille": "marseille", "olympique de marseille": "marseille",
        "lyon": "lyon", "monaco": "monaco", "lille": "lille", "rennes": "rennes",
        "leicester": "leicester city", "cardiff": "cardiff city",
        "huddersfield": "huddersfield town", "newcastle": "newcastle united",
        "tottenham": "tottenham hotspur", "brighton": "brighton and hove albion",
        "west ham": "west ham united", "norwich": "norwich city", "ipswich": "ipswich town",
        "angers": "angers sco", "angers sco": "angers sco", "nimes olympique": "nimes",
        "nimes": "nimes", "as monaco": "monaco", "ogc nice": "nice",
        "saint etienne": "saint etienne", "st etienne": "saint etienne",
        "as saint etienne": "saint etienne", "en avant guingamp": "guingamp",
        "stade de reims": "reims", "girondins de bordeaux": "bordeaux",
        "rc strasbourg alsace": "strasbourg", "athletic": "athletic bilbao",
        "real sociedad de futbol": "real sociedad", "valladolid": "real valladolid",
        "real valladolid": "real valladolid", "celta de vigo": "celta vigo",
        "rcd mallorca": "mallorca", "mallorca": "mallorca", "ca osasuna": "osasuna",
        "ud almeria": "almeria", "almeria": "almeria", "udinese calcio": "udinese",
        "cagliari calcio": "cagliari", "bologna 1909": "bologna", "acf fiorentina": "fiorentina",
        "us sassuolo": "sassuolo", "spal 2013": "spal", "parma calcio 1913": "parma",
        "genoa cfc": "genoa", "tsg hoffenheim": "hoffenheim", "hoffenheim": "hoffenheim",
        "rb leipzig": "leipzig", "leipzig": "leipzig", "werder bremen": "bremen",
        "sc freiburg": "freiburg", "freiburg": "freiburg", "vfb stuttgart": "stuttgart",
        "mainz 05": "mainz", "mainz": "mainz",
        "bor monchengladbach": "borussia monchengladbach", "fortuna dusseldorf": "dusseldorf",
        "hannover 96": "hannover", "nurnberg": "nurnberg", "dusseldorf": "dusseldorf",
        "internazionale milano": "internazionale", "espanyol de barcelona": "espanyol",
        "rayo vallecano de madrid": "rayo vallecano", "real betis balompie": "real betis",
        "ea guingamp": "guingamp", "girondins bordeaux": "bordeaux",
        "olympique marseille": "marseille", "stade rennais": "rennes",
        "chievo": "chievo verona", "lazio roma": "lazio",
        "spal 2013 ferrara": "spal", "espanyol barcelona": "espanyol",
    }
    return aliases.get(value, value)


def score_pair(match):
    score = match.get("score")
    # Most seasons use {"ft": [home, away]}, but some source rows encode
    # the full-time score directly as [home, away].
    if isinstance(score, list):
        ft = score
    elif isinstance(score, dict):
        ft = score.get("ft")
    else:
        ft = None
    if not isinstance(ft, list) or len(ft) != 2:
        return None
    if any(isinstance(x, bool) or not isinstance(x, int) or x < 0 for x in ft):
        return None
    return ft[0], ft[1]
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    override_path = OUT / "verified_score_overrides.json"
    override_payload = json.loads(override_path.read_text(encoding="utf-8")) if override_path.exists() else {"records": []}
    override_index = {
        (x["season"], x["league_code"], x["date"], x["home_team"], x["away_team"]): x
        for x in override_payload.get("records", [])
    }
    overrides_applied = []
    date_corrections_applied = []
    secondary_score_supplements = []
    odds_path = OUT / "historical_odds_2018_2026.jsonl"
    secondary_score_index = {}
    secondary_score_fixture_index = {}
    if odds_path.exists():
        with odds_path.open(encoding="utf-8") as odds_file:
            for odds_line in odds_file:
                if not odds_line.strip():
                    continue
                odds_row = json.loads(odds_line)
                hg, ag = odds_row.get("home_goals"), odds_row.get("away_goals")
                if isinstance(hg, int) and not isinstance(hg, bool) and hg >= 0 and isinstance(ag, int) and not isinstance(ag, bool) and ag >= 0:
                    key = (odds_row.get("season"), odds_row.get("league"), odds_row.get("date"),
                           normalize_team_for_score_join(odds_row.get("home_team", "")),
                           normalize_team_for_score_join(odds_row.get("away_team", "")))
                    secondary_score_index.setdefault(key, []).append(odds_row)
                    fixture_key = (odds_row.get("season"), odds_row.get("league"),
                                   normalize_team_for_score_join(odds_row.get("home_team", "")),
                                   normalize_team_for_score_join(odds_row.get("away_team", "")))
                    secondary_score_fixture_index.setdefault(fixture_key, []).append(odds_row)
    records, sources, skipped = [], [], []
    for season in SEASONS:
        for league, code in LEAGUES.items():
            url = f"{BASE.rstrip('/')}/{season}/{code}.json"
            try:
                raw = fetch(url)
                payload = json.loads(raw)
                if not isinstance(payload.get("matches"), list):
                    raise ValueError("JSON missing matches[]")
                imported_here = 0
                for idx, match in enumerate(payload["matches"]):
                    if not isinstance(match, dict):
                        continue
                    home, away = match.get("team1"), match.get("team2")
                    source_date = str(match.get("date", ""))[:10]
                    date = normalize_source_date(season, league, source_date)
                    # Preserve every corrected source date in the manifest audit.
                    if date != source_date:
                        date_corrections_applied.append({
                            "season": season, "league": league, "league_code": code,
                            "source_date": source_date, "normalized_date": date,
                            "home_team": home, "away_team": away,
                            "reason": "OpenFootball source has resumed 2019-20 PL fixtures mislabeled as July 2019; fixtures belong to July 2020",
                            "source_url": url,
                        })
                    override = override_index.get((season, code, date, home, away))
                    if override:
                        score = match.get("score")
                        if not isinstance(score, dict):
                            score = {}
                            match["score"] = score
                        existing = score.get("ft")
                        expected = [override["home_goals"], override["away_goals"]]
                        if existing is not None and existing != expected:
                            raise ValueError(f"Verified score override conflicts with source for {date} {home} vs {away}")
                        score["ft"] = expected
                        overrides_applied.append({
                            "season": season, "league_code": code, "date": date,
                            "home_team": home, "away_team": away, "score_ft": expected,
                            "verification_url": override["verification_url"],
                        })
                    pair = score_pair(match)
                    score_source = "OpenFootball/football.json"
                    supplemental_source_url = None
                    if pair is None and isinstance(home, str) and isinstance(away, str):
                        score_key = (season, league, date, normalize_team_for_score_join(home),
                                     normalize_team_for_score_join(away))
                        candidates = secondary_score_index.get(score_key, [])
                        date_matched = True
                        if not candidates:
                            # A fixture can be safely matched without its date only
                            # when the season/league/home/away tuple is unique.
                            fixture_key = (season, league, normalize_team_for_score_join(home),
                                           normalize_team_for_score_join(away))
                            candidates = secondary_score_fixture_index.get(fixture_key, [])
                            date_matched = False
                        if len(candidates) == 1:
                            candidate = candidates[0]
                            pair = (candidate["home_goals"], candidate["away_goals"])
                            score_source = "OpenFootball/football.json + football-data.co.uk score supplement"
                            supplemental_source_url = candidate.get("source_url")
                            secondary_score_supplements.append({
                                "season": season, "league": league, "date": date,
                                "home_team": home, "away_team": away,
                                "score_ft": list(pair), "supplement_source_date": candidate.get("date"),
                                "date_matched": date_matched, "supplement_source_url": supplemental_source_url,
                            })
                    if pair is None or not isinstance(home, str) or not home.strip() or not isinstance(away, str) or not away.strip() or len(date) != 10:
                        continue
                    try:
                        datetime.strptime(date, "%Y-%m-%d")
                    except ValueError:
                        continue
                    hg, ag = pair
                    rec = {
                        "match_id": f"openfootball:{season}:{code}:{date}:{home.strip()}:{away.strip()}",
                        "date": date, "season": season, "league": league,
                        "source": score_source, "source_url": url,
                        "home_team": home.strip(), "away_team": away.strip(),
                        "home_goals": hg, "away_goals": ag,
                        "result": "H" if hg > ag else "A" if hg < ag else "D",
                    }
                    if supplemental_source_url:
                        rec["supplemental_score_source_url"] = supplemental_source_url
                    records.append(rec)
                    imported_here += 1
                sources.append({
                    "season": season, "league": league, "url": url,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "source_bytes": len(raw), "matches_in_source": len(payload["matches"]),
                    "completed_matches_imported": imported_here, "status": "imported",
                })
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
                skipped.append({"season": season, "league": league, "url": url, "status": "skipped", "reason": str(exc)})
            time.sleep(0.08)

    # Stable de-duplication by source identity, then chronological order.
    unique = {}
    for r in records:
        unique[r["match_id"]] = r
    records = sorted(unique.values(), key=lambda r: (r["date"], r["league"], r["home_team"], r["away_team"]))
    if not records:
        print("ERROR: no completed matches imported; refusing to overwrite existing dataset.", file=sys.stderr)
        return 2
    # A partial source fetch must never silently replace a previously complete
    # dataset. Permit partial imports only through an explicit opt-in for recovery.
    if skipped and os.environ.get("ALLOW_PARTIAL_IMPORT") != "1":
        print(
            f"ERROR: {len(skipped)} season/league source(s) failed; refusing to overwrite "
            "the dataset with a partial import. Fix the source/network issue or set "
            "ALLOW_PARTIAL_IMPORT=1 only for an explicitly reviewed recovery run.",
            file=sys.stderr,
        )
        print(json.dumps({"sources_skipped": skipped}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 3

    jsonl = OUT / "openfootball_2018_2025.jsonl"
    with jsonl.open("w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")

    teams = sorted({r["home_team"] for r in records} | {r["away_team"] for r in records})
    leagues = sorted({r["league"] for r in records})
    seasons = sorted({r["season"] for r in records})
    results = Counter(r["result"] for r in records)
    counts = Counter(r["league"] for r in records)
    manifest = {
        "dataset": "openfootball_2018_2025",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_project": "https://github.com/openfootball/football.json",
        "license_note": "OpenFootball states its datasets are dedicated to the public domain; retain source attribution.",
        "scope_requested": {"seasons": SEASONS, "leagues": LEAGUES},
        "records_imported": len(records), "unique_teams": len(teams),
        "leagues_present": leagues, "seasons_present": seasons,
        "records_by_league": dict(sorted(counts.items())),
        "results_distribution": dict(sorted(results.items())),
        "sources_imported": sources, "sources_skipped": skipped,
        "verified_score_overrides_applied": overrides_applied,
        "verified_score_overrides_count": len(overrides_applied),
        "source_date_corrections_applied": date_corrections_applied,
        "source_date_corrections_count": len(date_corrections_applied),
        "secondary_score_supplements_applied": secondary_score_supplements,
        "secondary_score_supplements_count": len(secondary_score_supplements),
        "duplicate_rows_removed": len(unique) - len(records),
        "schema": ["match_id", "date", "season", "league", "source", "source_url", "home_team", "away_team", "home_goals", "away_goals", "result"],
        "limitations": [
            "Results-only dataset; no odds, xG, lineups, injuries, or archived pre-match predictions.",
            "Explicit source date corrections are recorded above; original source dates remain auditable in the manifest.",
            "Source coverage varies by season and league; inspect sources_skipped before backtesting.",
            "Do not use current-season/post-match information as pre-match features."
        ],
    }
    (OUT / "import_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "data" / "teams.json").write_text(json.dumps({"team_count": len(teams), "teams": teams}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "data" / "league_params.json").write_text(json.dumps({
        "source": "derived from imported completed scores; descriptive priors only, not calibrated production parameters",
        "leagues": {
            league: {
                "matches": sum(1 for r in records if r["league"] == league),
                "mean_home_goals": round(sum(r["home_goals"] for r in records if r["league"] == league) / sum(1 for r in records if r["league"] == league), 4),
                "mean_away_goals": round(sum(r["away_goals"] for r in records if r["league"] == league) / sum(1 for r in records if r["league"] == league), 4),
                "home_win_rate": round(sum(r["result"] == "H" for r in records if r["league"] == league) / sum(1 for r in records if r["league"] == league), 4),
                "draw_rate": round(sum(r["result"] == "D" for r in records if r["league"] == league) / sum(1 for r in records if r["league"] == league), 4),
                "away_win_rate": round(sum(r["result"] == "A" for r in records if r["league"] == league) / sum(1 for r in records if r["league"] == league), 4),
            } for league in leagues
        }
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "status": "IMPORTED_WITH_AUDIT",
        "verified_score_overrides_applied": len(overrides_applied),
        "records_imported": len(records), "unique_teams": len(teams),
        "leagues_present": len(leagues), "seasons_present": len(seasons),
        "sources_imported": len(sources), "sources_skipped": len(skipped),
        "records_by_league": dict(sorted(counts.items())),
        "jsonl": str(jsonl.relative_to(ROOT)),
        "manifest": str((OUT / "import_manifest.json").relative_to(ROOT)),
    }, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
