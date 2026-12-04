#!/usr/bin/env python3
"""Import historical 1X2 and over/under odds from football-data.co.uk CSV archives."""
from __future__ import annotations
import csv
import hashlib
import io
import json
import math
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data/matches"
OUT = OUT_DIR / "historical_odds_2018_2026.jsonl"
MANIFEST = OUT_DIR / "historical_odds_manifest.json"
SEASONS = {
    "2018-19": "1819", "2019-20": "1920", "2020-21": "2021",
    "2021-22": "2122", "2022-23": "2223", "2023-24": "2324",
    "2024-25": "2425", "2025-26": "2526",
}
LEAGUES = {
    "england_premier_league": "E0",
    "germany_bundesliga": "D1",
    "spain_la_liga": "SP1",
    "italy_serie_a": "I1",
    "france_ligue_1": "F1",
}
BASE_URL = "https://www.football-data.co.uk/mmz4281"
USER_AGENT = "M99.7-historical-odds-import/1.0"


def parse_number(value):
    if value is None:
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number <= 1.0:
        return None
    return round(number, 4)


def parse_date(value):
    value = str(value or "").strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def first_complete_odds(row, prefix):
    keys = (prefix + "H", prefix + "D", prefix + "A")
    values = [parse_number(row.get(key)) for key in keys]
    if any(value is None for value in values):
        return None
    return {"home": values[0], "draw": values[1], "away": values[2], "source": prefix}


def first_complete_totals(row):
    """Select both 2.5-goal prices from one source, never mix fallback legs."""
    for prefix in ("Avg", "B365"):
        over = parse_number(row.get(prefix + ">2.5"))
        under = parse_number(row.get(prefix + "<2.5"))
        if over is not None and under is not None:
            return {"over_2_5": over, "under_2_5": under, "source": prefix}
    return None


def parse_handicap_line(value):
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or abs(number) > 20:
        return None
    return round(number, 4)


def first_complete_handicap(row):
    line = parse_handicap_line(row.get("AHh"))
    if line is None:
        return None
    for prefix in ("AvgAH", "B365AH", "MaxAH", "PAH"):
        home, away = parse_number(row.get(prefix + "H")), parse_number(row.get(prefix + "A"))
        if home is not None and away is not None:
            return {"line_home": line, "home": home, "away": away, "source": prefix}
    return None


def parse_csv_bytes(raw, season, league, league_code, url):
    # football-data CSVs are generally UTF-8 or Windows-1252 and may carry a BOM.
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    records = []
    for row_number, row in enumerate(reader, start=2):
        date = parse_date(row.get("Date"))
        home, away = str(row.get("HomeTeam") or "").strip(), str(row.get("AwayTeam") or "").strip()
        if not date or not home or not away:
            continue
        avg_1x2 = first_complete_odds(row, "Avg")
        b365_1x2 = first_complete_odds(row, "B365")
        preferred = avg_1x2 or b365_1x2
        if preferred is None:
            continue
        total_odds = first_complete_totals(row)
        handicap_odds = first_complete_handicap(row)
        hg, ag = None, None
        try:
            if str(row.get("FTHG", "")).strip() != "" and str(row.get("FTAG", "")).strip() != "":
                hg, ag = int(float(row["FTHG"])), int(float(row["FTAG"]))
                if hg < 0 or ag < 0:
                    hg, ag = None, None
        except (TypeError, ValueError):
            hg, ag = None, None
        result = row.get("FTR")
        if result not in ("H", "D", "A") and hg is not None and ag is not None:
            result = "H" if hg > ag else "A" if hg < ag else "D"
        if result not in ("H", "D", "A"):
            result = None
        records.append({
            "odds_id": f"football-data:{season}:{league_code}:{date}:{home}:{away}",
            "date": date, "season": season, "league": league,
            "home_team": home, "away_team": away,
            "home_goals": hg, "away_goals": ag, "result": result,
            "odds_1x2": preferred,
            "odds_1x2_average": avg_1x2,
            "odds_1x2_b365": b365_1x2,
            "odds_over_under_2_5": total_odds,
            "odds_asian_handicap": handicap_odds,
            "source": "football-data.co.uk",
            "source_url": url, "source_csv_row": row_number,
        })
    return records


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code not in {408, 429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt == 2:
                raise
        time.sleep(attempt + 1)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    records, sources, skipped = [], [], []
    for season, season_code in SEASONS.items():
        for league, league_code in LEAGUES.items():
            url = f"{BASE_URL}/{season_code}/{league_code}.csv"
            try:
                raw = fetch(url)
                rows = parse_csv_bytes(raw, season, league, league_code, url)
                records.extend(rows)
                sources.append({
                    "season": season, "league": league, "league_code": league_code,
                    "url": url, "sha256": hashlib.sha256(raw).hexdigest(),
                    "source_bytes": len(raw), "odds_rows_imported": len(rows),
                    "status": "imported" if rows else "no_odds_rows",
                })
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                skipped.append({"season": season, "league": league, "url": url,
                                "status": "skipped", "reason": str(exc)})
            time.sleep(0.05)
    # A successful process must not silently replace a complete archive with
    # only the sources that happened to download during this run.
    incomplete = skipped + [source for source in sources if source["status"] != "imported"]
    expected_sources = len(SEASONS) * len(LEAGUES)
    if incomplete or len(sources) != expected_sources:
        raise SystemExit(json.dumps({
            "status": "IMPORT_ABORTED_INCOMPLETE_SOURCES",
            "expected_source_files": expected_sources,
            "complete_source_files": sum(source["status"] == "imported" for source in sources),
            "failed_sources": incomplete,
            "existing_archive_and_manifest_unchanged": True,
        }, ensure_ascii=False))
    unique = {}
    duplicates = 0
    for record in records:
        if record["odds_id"] in unique:
            duplicates += 1
        unique[record["odds_id"]] = record
    records = sorted(unique.values(), key=lambda r: (r["date"], r["league"], r["odds_id"]))
    if not records:
        raise SystemExit("No historical odds rows imported; refusing to overwrite existing data")
    if duplicates:
        raise SystemExit("Duplicate odds IDs found; refusing to publish inconsistent dataset/source row counts")
    with OUT.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    by_league = Counter(record["league"] for record in records)
    by_season = Counter(record["season"] for record in records)
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_project": "https://www.football-data.co.uk/",
        "dataset": "historical_odds_2018_2026",
        "seasons_requested": list(SEASONS),
        "leagues_requested": LEAGUES,
        "records_imported": len(records),
        "records_with_asian_handicap_odds": sum(record.get("odds_asian_handicap") is not None for record in records),
        "timestamped_pre_match_odds_verified": False,
        "duplicate_rows_replaced": duplicates,
        "records_by_league": dict(sorted(by_league.items())),
        "records_by_season": dict(sorted(by_season.items())),
        "sources_imported": sources,
        "sources_skipped": skipped,
        "limitations": [
            "Bookmaker and average odds fields vary by season and match; inspect each record's odds source.",
            "The imported average odds are not asserted to be timestamped closing odds.",
            "Team names and dates require a separate audited join to the result dataset before model evaluation.",
            "Odds presence does not establish betting profitability; transaction costs and staking rules are not included."
        ],
        "status": "IMPORTED_WITH_WARNINGS" if skipped or any(s["odds_rows_imported"] == 0 for s in sources) else "IMPORTED",
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "records_imported": len(records),
                      "records_by_league": manifest["records_by_league"],
                      "records_by_season": manifest["records_by_season"],
                      "sources_imported": len(sources), "sources_skipped": len(skipped),
                      "duplicate_rows_replaced": duplicates}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


