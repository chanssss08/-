#!/usr/bin/env python3
"""Join historical odds to results conservatively and score a de-vigged 1X2 market baseline."""
from __future__ import annotations
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATCHES = ROOT / "data/matches/openfootball_2018_2025.jsonl"
ODDS = ROOT / "data/matches/historical_odds_2018_2026.jsonl"
OUT = ROOT / "data/matches/market_odds_backtest.json"
CLASSES = ("H", "D", "A")

# Explicit aliases for common source-specific team labels. These are used only
# for odds-to-results joining, never to rewrite the underlying source datasets.
ALIASES = {
    "man city": "manchester city", "man utd": "manchester united", "man united": "manchester united",
    "spurs": "tottenham hotspur", "wolves": "wolverhampton wanderers",
    "west brom": "west bromwich albion", "bournemouth": "bournemouth",
    "bayern munich": "bayern munchen", "m gladbach": "borussia monchengladbach",
    "gladbach": "borussia monchengladbach", "dortmund": "borussia dortmund",
    "leverkusen": "bayer leverkusen", "ein frankfurt": "eintracht frankfurt",
    "ath madrid": "atletico madrid", "atletico de madrid": "atletico madrid", "ath bilbao": "athletic bilbao",
    "atletico madrid": "atletico madrid", "club atletico de madrid": "atletico madrid",
    "sociedad": "real sociedad", "celta": "celta vigo", "alaves": "deportivo alaves",
    "betis": "real betis", "inter": "internazionale", "milan": "ac milan",
    "roma": "as roma", "verona": "hellas verona", "sassuolo": "sassuolo",
    "paris sg": "paris saint germain", "psg": "paris saint germain",
    "marseille": "marseille", "olympique de marseille": "marseille",
    "lyon": "lyon", "olympique lyonnais": "lyon", "monaco": "monaco",
    "lille": "lille", "rennes": "rennes",
    "leeds": "leeds united", "luton": "luton town", "nott m forest": "nottingham forest", "leicester": "leicester city", "cardiff": "cardiff city",
    "huddersfield": "huddersfield town", "newcastle": "newcastle united",
    "tottenham": "tottenham hotspur", "brighton": "brighton and hove albion",
    "west ham": "west ham united", "norwich": "norwich city", "ipswich": "ipswich town",
    "angers": "angers sco", "angers sco": "angers sco", "estac troyes": "troyes", "clermont foot 63": "clermont", "stade brestois 29": "brest", "nimes olympique": "nimes",
    "nimes": "nimes", "as monaco": "monaco", "ogc nice": "nice",
    "saint etienne": "saint etienne", "st etienne": "saint etienne",
    "as saint etienne": "saint etienne", "en avant guingamp": "guingamp",
    "stade de reims": "reims", "giron dins de bordeaux": "bordeaux",
    "girondins de bordeaux": "bordeaux", "rc strasbourg alsace": "strasbourg", "strasbourg alsace": "strasbourg",
    "athletic": "athletic bilbao", "athletic bilbao": "athletic bilbao",
    "real sociedad de futbol": "real sociedad", "valladolid": "real valladolid",
    "real valladolid": "real valladolid", "celta de vigo": "celta vigo",
    "rcd mallorca": "mallorca", "mallorca": "mallorca", "ca osasuna": "osasuna",
    "ud almeria": "almeria", "almeria": "almeria",
    "udinese calcio": "udinese", "cagliari calcio": "cagliari",
    "bologna 1909": "bologna", "acf fiorentina": "fiorentina",
    "us sassuolo": "sassuolo", "spal 2013": "spal", "parma calcio 1913": "parma",
    "genoa cfc": "genoa", "sampdoria": "sampdoria",
    "tsg hoffenheim": "hoffenheim", "hoffenheim": "hoffenheim", "bielefeld": "arminia bielefeld",
    "rb leipzig": "leipzig", "leipzig": "leipzig", "werder bremen": "bremen",
    "sc freiburg": "freiburg", "freiburg": "freiburg", "sc paderborn 07": "paderborn", "paderborn 07": "paderborn", "vfb stuttgart": "stuttgart",
    "mainz 05": "mainz", "mainz": "mainz",
    "bor monchengladbach": "borussia monchengladbach", "fortuna dusseldorf": "dusseldorf",
    "hannover 96": "hannover", "nurnberg": "nurnberg", "dusseldorf": "dusseldorf",
    "internazionale milano": "internazionale", "espanyol de barcelona": "espanyol",
    "rayo vallecano de madrid": "rayo vallecano", "racing de lens": "lens", "real betis balompie": "real betis",
    "ea guingamp": "guingamp", "girondins bordeaux": "bordeaux",
    "olympique marseille": "marseille", "stade rennais": "rennes",
    "chievo": "chievo verona", "lazio roma": "lazio",
    "spal 2013 ferrara": "spal", "espanyol barcelona": "espanyol",
    "espanol": "espanyol", "vallecano": "rayo vallecano",
    # 2025-26 promoted-club naming variants across football-data/OpenFootball.
    "hamburg": "hamburger", "oviedo": "real oviedo",
    "pisa sporting": "pisa", "pisa calcio": "pisa", "pisa 1909": "pisa",
}


def normalize_team(name: str) -> str:
    value = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    tokens = [token for token in value.split() if token not in {"fc", "cf", "afc", "aj", "srl", "the", "club", "osc", "hsc", "fco", "ud", "sc", "cfc", "ac", "as", "ogc", "rc", "rcd", "ca", "sm", "sco", "bsc", "vfb", "vfl", "tsg", "rb", "fsv", "sv", "uc", "ssc", "us", "acf", "sd", "cd", "bc", "ss", "spvgg", "calcio", "1907", "07", "1903", "1910", "1913", "1919", "1", "1899", "1901", "98", "96", "05", "04", "1846", "1848"}]
    value = " ".join(tokens)
    return ALIASES.get(value, value)


def fixture_key(row):
    return (row.get("season"), row.get("league"), row.get("date"),
            normalize_team(row.get("home_team", "")), normalize_team(row.get("away_team", "")))


def fixture_identity_key(row):
    return (row.get("season"), row.get("league"),
            normalize_team(row.get("home_team", "")), normalize_team(row.get("away_team", "")))


def unmatched_team_audit(unmatched_rows):
    """Summarize unmatched source labels by season, league, side, and normalized identity."""
    grouped = defaultdict(Counter)
    for row in unmatched_rows:
        for side in ("home", "away"):
            raw = str(row.get(f"{side}_team") or "").strip()
            if not raw:
                continue
            key = (str(row.get("season") or ""), str(row.get("league") or ""), side, normalize_team(raw))
            grouped[key][raw] += 1
    return [
        {
            "season": season,
            "league": league,
            "side": side,
            "normalized_name": normalized,
            "source_names": [
                {"name": name, "unmatched_occurrences": count}
                for name, count in sorted(names.items(), key=lambda item: (-item[1], item[0]))
            ],
        }
        for (season, league, side, normalized), names in sorted(grouped.items())
    ]


def market_probabilities(odds):
    values = [odds.get("home"), odds.get("draw"), odds.get("away")]
    if any(not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x <= 1 for x in values):
        return None
    inverse = [1.0 / x for x in values]
    total = sum(inverse)
    if not math.isfinite(total) or total <= 0:
        return None
    return dict(zip(CLASSES, (x / total for x in inverse)))


def score_metrics(predictions):
    if not predictions:
        return {"matches": 0, "log_loss": None, "brier_score": None}
    n = len(predictions)
    return {
        "matches": n,
        "log_loss": round(sum(p["log_loss"] for p in predictions) / n, 6),
        "brier_score": round(sum(p["brier_score"] for p in predictions) / n, 6),
    }


def main() -> int:
    if not MATCHES.exists() or not ODDS.exists():
        raise SystemExit("Missing results dataset or historical odds dataset")
    matches = [json.loads(line) for line in MATCHES.read_text(encoding="utf-8").splitlines() if line.strip()]
    odds_rows = [json.loads(line) for line in ODDS.read_text(encoding="utf-8").splitlines() if line.strip()]
    index = defaultdict(list)
    fixture_index = defaultdict(list)
    for row in matches:
        index[fixture_key(row)].append(row)
        fixture_index[fixture_identity_key(row)].append(row)
    predictions, unmatched, ambiguous, invalid, date_mismatch_joins = [], [], [], [], []
    for odds_row in odds_rows:
        key = fixture_key(odds_row)
        candidates = index.get(key, [])
        date_matched = bool(candidates)
        if len(candidates) == 0:
            candidates = fixture_index.get(fixture_identity_key(odds_row), [])
            date_matched = False
        if len(candidates) == 0:
            unmatched.append({"odds_id": odds_row.get("odds_id"), "date": odds_row.get("date"),
                              "season": odds_row.get("season"), "league": odds_row.get("league"),
                              "home_team": odds_row.get("home_team"), "away_team": odds_row.get("away_team")})
            continue
        if len(candidates) != 1:
            ambiguous.append({"key": list(key), "candidate_count": len(candidates)})
            continue
        match = candidates[0]
        if not date_matched:
            date_mismatch_joins.append({
                "odds_id": odds_row.get("odds_id"), "odds_date": odds_row.get("date"),
                "result_date": match.get("date"), "season": match.get("season"),
                "league": match.get("league"), "home_team": match.get("home_team"),
                "away_team": match.get("away_team"),
            })
        probabilities = market_probabilities(odds_row.get("odds_1x2") or {})
        if probabilities is None:
            invalid.append({"odds_id": odds_row.get("odds_id"), "reason": "invalid/incomplete 1X2 odds"})
            continue
        actual = match.get("result")
        if actual not in CLASSES:
            invalid.append({"odds_id": odds_row.get("odds_id"), "reason": "joined result has invalid class"})
            continue
        predictions.append({
            "match_id": match["match_id"], "date": match["date"], "season": match["season"],
            "league": match["league"], "actual": actual, "probabilities": probabilities,
            "odds_date": odds_row.get("date"), "date_matched": date_matched,
            "odds_source": (odds_row.get("odds_1x2") or {}).get("source"),
            "odds_1x2": odds_row.get("odds_1x2"),
            "log_loss": -math.log(max(1e-15, probabilities[actual])),
            "brier_score": sum((probabilities[c] - (1.0 if c == actual else 0.0)) ** 2 for c in CLASSES),
        })
    if not predictions:
        raise SystemExit("No uniquely joined valid market-odds predictions")
    by_league = {}
    for league in sorted({p["league"] for p in predictions}):
        group = [p for p in predictions if p["league"] == league]
        by_league[league] = score_metrics(group)
    by_season = {}
    for season in sorted({p["season"] for p in predictions}):
        group = [p for p in predictions if p["season"] == season]
        by_season[season] = score_metrics(group)
    by_odds_source = {}
    for source in sorted({p["odds_source"] or "unknown" for p in predictions}):
        by_odds_source[source] = score_metrics([p for p in predictions if (p["odds_source"] or "unknown") == source])

    same_fixture_comparison = {}
    model_reports = {
        "score_only": ROOT / "data/matches/score_only_baseline_backtest.json",
        "team_poisson": ROOT / "data/matches/team_poisson_backtest.json",
    }
    market_by_id = {p["match_id"]: p for p in predictions}
    for model_name, report_path in model_reports.items():
        if not report_path.exists():
            same_fixture_comparison[model_name] = {"status": "MODEL_REPORT_UNAVAILABLE"}
            continue
        model_report = json.loads(report_path.read_text(encoding="utf-8"))
        model_by_id = {p["match_id"]: p for p in model_report.get("predictions", [])}
        common_ids = sorted(set(market_by_id) & set(model_by_id))
        market_common, model_common = [], []
        inconsistent_actuals = 0
        for match_id in common_ids:
            market_row, model_row = market_by_id[match_id], model_by_id[match_id]
            if market_row["actual"] != model_row.get("actual"):
                inconsistent_actuals += 1
                continue
            actual = market_row["actual"]
            for dest, source in ((market_common, market_row), (model_common, model_row)):
                probs = source.get("probabilities", {})
                dest.append({
                    "log_loss": -math.log(max(1e-15, probs.get(actual, 0.0))),
                    "brier_score": sum((probs.get(cls, 0.0) - (1.0 if cls == actual else 0.0)) ** 2 for cls in CLASSES),
                })
        same_fixture_comparison[model_name] = {
            "matches": len(market_common),
            "market_odds": score_metrics(market_common),
            "model_baseline": score_metrics(model_common),
            "actual_result_mismatches_excluded": inconsistent_actuals,
        }
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "MARKET_PROBABILITY_BASELINE_DIAGNOSTIC_NOT_PROFITABILITY_VALIDATION",
        "results_records": len(matches), "odds_records": len(odds_rows),
        "unique_valid_matches_scored": len(predictions),
        "match_join_coverage_of_odds_records": round(len(predictions) / len(odds_rows), 6) if odds_rows else None,
        "market_metrics": score_metrics(predictions),
        "same_fixture_model_comparison": same_fixture_comparison,
        "by_league": by_league, "by_season": by_season, "by_odds_source": by_odds_source,
        "date_mismatch_join_count": len(date_mismatch_joins),
        "date_mismatch_join_sample": date_mismatch_joins[:100],
        "unmatched_odds_count": len(unmatched), "unmatched_odds_sample": unmatched[:100],
        "unmatched_team_name_audit": unmatched_team_audit(unmatched),
        "ambiguous_join_count": len(ambiguous), "ambiguous_join_sample": ambiguous[:100],
        "invalid_row_count": len(invalid), "invalid_row_sample": invalid[:100],
        "method": "For each joined fixture, inverse decimal 1X2 odds are normalized to sum to one (proportional overround removal), then scored against the recorded result.",
        "limitations": [
            "No claims that Avg odds are closing odds; timestamp semantics vary by source.",
            "Probability metrics are not betting ROI, profit, closing-line value, or staking validation.",
            "Only exact date plus conservative normalized team names are joined; unmatched records are not force-matched.",
            "The historical market baseline does not yet include odds movement, Asian handicap, or calibrated goal-total markets."
        ],
        "predictions": predictions,
    }
    # Atomic report publication: a runner interruption must not truncate the prior
    # verified report to a zero-byte file. Validate the staged JSON before replacing it.
    staged_output = OUT.with_name(OUT.name + ".tmp")
    staged_output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with staged_output.open("r", encoding="utf-8") as staged_file:
        staged_report = json.load(staged_file)
    if not isinstance(staged_report, dict) or staged_report.get("status") != report.get("status"):
        staged_output.unlink(missing_ok=True)
        raise RuntimeError("staged_market_odds_report_validation_failed")
    staged_output.replace(OUT)
    diagnostic_groups = []
    seen_groups = set()
    for unmatched_row in unmatched[:10]:
        group_key = (unmatched_row["season"], unmatched_row["league"])
        if group_key in seen_groups:
            continue
        seen_groups.add(group_key)
        names = sorted({r["home_team"] for r in matches if r["season"] == group_key[0] and r["league"] == group_key[1]} |
                       {r["away_team"] for r in matches if r["season"] == group_key[0] and r["league"] == group_key[1]})
        odds_names = sorted({r["home_team"] for r in odds_rows if r["season"] == group_key[0] and r["league"] == group_key[1]} |
                            {r["away_team"] for r in odds_rows if r["season"] == group_key[0] and r["league"] == group_key[1]})
        diagnostic_groups.append({"season": group_key[0], "league": group_key[1],
                                  "result_team_names": names, "odds_team_names": odds_names})
    print(json.dumps({"status": report["status"], "results_records": len(matches),
                      "odds_records": len(odds_rows), "unique_valid_matches_scored": len(predictions),
                      "match_join_coverage_of_odds_records": report["match_join_coverage_of_odds_records"],
                      "market_metrics": report["market_metrics"],
                      "same_fixture_model_comparison": report["same_fixture_model_comparison"],
                      "unmatched_odds_count": len(unmatched),
                      "unmatched_odds_sample": unmatched[:20],
                      "unmatched_result_team_names": diagnostic_groups,
                      "date_mismatch_join_count": len(date_mismatch_joins),
                      "date_mismatch_join_sample": date_mismatch_joins[:20],
                      "ambiguous_join_count": len(ambiguous), "invalid_row_count": len(invalid)},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
