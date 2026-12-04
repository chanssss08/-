"""M100 measured-xG component ablations on identical calendar-prior fixtures.

An engineering diagnostic, NOT a pre-match replay or untouched holdout.
Understat historical archive receipts may have been acquired after these matches.
No odds, recent wins, starting lineups or target goals enter predictions.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from historical_model import DEFAULTS, _estimate_prior_xg
from scripts.import_understat_xg import norm_team

CANDIDATES = ("full_xg", "league_only", "attack_only", "defence_only", "neutralize_league_venue_rate")
CLASSES = ("H", "D", "A")


def probability_1x2(home, away, *, max_goals=30):
    if (type(home) not in (int, float) or type(away) not in (int, float)
            or not all(math.isfinite(x) and 0 <= x <= 8 for x in (home, away))
            or type(max_goals) is not int or not 25 <= max_goals <= 60):
        raise ValueError("invalid_poisson_means")
    def pmf(value):
        values = [math.exp(-value)]
        for k in range(1, max_goals+1):
            values.append(values[-1]*value/k)
        return values
    ph, pa = pmf(home), pmf(away)
    mass = sum(ph) * sum(pa)
    if mass <= 0:
        raise ValueError("vanishing_matrix_mass")
    cumul_away = 0.0
    win = draw = 0.0
    for k, prob in enumerate(ph):
        win += prob*cumul_away
        draw += prob*pa[k]
        cumul_away += pa[k]
    return {"H": win/mass, "D": draw/mass, "A": 1-(win+draw)/mass}


def _rates_cases(estimate):
    r = estimate["rates"]
    h, a = estimate["home"], estimate["away"]
    ratio = math.sqrt(r["league_home"]/r["league_away"])
    return {
        "full_xg": (h, a),
        "league_only": (r["league_home"], r["league_away"]),
        "attack_only": (r["home_attack"], r["away_attack"]),
        "defence_only": (r["away_defence"], r["home_defence"]),
        "neutralize_league_venue_rate": (h/ratio, a*ratio),
    }


def _validate_rows(raw_rows):
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ValueError("historical_xg_archive_empty_or_invalid")
    normalized = []
    ids, fixtures = set(), set()
    for i, raw in enumerate(raw_rows):
        if not isinstance(raw, dict):
            raise ValueError(f"row_{i}_invalid")
        try:
            day = date.fromisoformat(raw["date"])
            season = raw["season_start_year"]
            league = raw["league"]
            mid = raw["source_match_id"]
            home = norm_team(raw["home_team"])
            away = norm_team(raw["away_team"])
            source = raw["source"]
            xh, xa = raw["home_xg"], raw["away_xg"]
            gh, ga = raw["home_goals"], raw["away_goals"]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"row_{i}_missing_fields") from exc
        if (type(season) is not int or not 2018 <= season <= 2100
                or not isinstance(league, str) or not league
                or not isinstance(mid, str) or not mid
                or not home or not away or home == away
                or source != "Understat"
                or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 20
                       for v in (xh, xa))
                or any(type(v) is not int or not 0 <= v <= 50 for v in (gh, ga))
                or day.year not in (season, season+1)):
            raise ValueError(f"row_{i}_invalid_source_or_measurement")
        sid, fixture = (league, mid), (league, day.isoformat(), home, away)
        if sid in ids or fixture in fixtures:
            raise ValueError(f"row_{i}_duplicate_source_or_fixture")
        ids.add(sid); fixtures.add(fixture)
        normalized.append((day, league, mid, {
            "match_id": mid, "competition": league, "date": day.isoformat(),
            "home_team": home, "away_team": away, "home_xg": xh, "away_xg": xa,
            "season_start_year": season,
            "completed": True,
        }, "H" if gh > ga else "A" if gh < ga else "D"))
    return sorted(normalized, key=lambda x: (x[0], x[1], x[2]))


def evaluate_component_ablation(raw_rows, *, include_cases=False):
    """Score every candidate on exactly the same fixture IDs after date-batch freeze.

    An identical underlying fixture can enter league mean AND venue team rates.
    These are correlated estimators, NOT separately added feature weights.
    Ablating attack, defence, league rates tests incremental predictive content.
    Venue-rate neutralization is a PARTIAL venue diagnostic, not complete removal
    of all home-vs-away information.
    """
    rows = _validate_rows(raw_rows)
    if type(include_cases) is not bool:
        raise ValueError("invalid_case_option")
    priors = defaultdict(list)
    batches = defaultdict(list)
    for row in rows:
        batches[row[0]].append(row)
    accum = {name: defaultdict(lambda: [0, 0., 0., 0]) for name in CANDIDATES}
    cases = []
    exclusions = Counter()
    for day in sorted(batches):
        # Freeze all league priors once per calendar day. No same-day fixture xG enters.
        day_cases = []
        for _, league, match_id, target, actual in batches[day]:
            estimate = _estimate_prior_xg(priors[league], target, DEFAULTS)
            if estimate["status"] != "ESTIMATED":
                exclusions[estimate["issues"][0]] += 1
                continue
            variants = _rates_cases(estimate)
            probabilities = {}
            for name in CANDIDATES:
                home, away = variants[name]
                if not all(math.isfinite(m) and 0 <= m <= 8 for m in (home, away)):
                    raise ValueError("component_forecast_outside_supported_range")
                probs = probability_1x2(home, away)
                probabilities[name] = probs
                acc = accum[name][(league, str(target["season_start_year"]), target["date"][:7])]
                acc[0] += 1
                acc[1] -= math.log(max(probs[actual], 1e-15))
                acc[2] += sum((probs[outcome] - (outcome == actual)) ** 2 for outcome in CLASSES)
                acc[3] += max(CLASSES, key=probs.get) == actual
            day_cases.append({
                "match_id": match_id, "date": target["date"], "league": league,
                "season_start_year": target["season_start_year"],
                "actual": actual, "probabilities": probabilities,
                "max_training_date": priors[league][-1][0].isoformat(),
            })
        # Append historical xG from this date ONLY after the whole day's predictions.
        for _, league, match_id, target, _ in batches[day]:
            priors[league].append((day, match_id, target))
        cases.extend(day_cases)

    def aggregate(which):
        # Summarize at same-fixture granularity; every variant has same counts.
        n, loss, brier, hits = 0, 0.0, 0.0, 0
        for v in which:
            n += v[0]
            loss += v[1]
            brier += v[2]
            hits += v[3]
        return {"matches": n, "log_loss": round(loss/n, 6) if n else None,
                "brier": round(brier/n, 6) if n else None,
                "top_choice_accuracy": round(hits/n, 6) if n else None}

    overall = {name: aggregate(accum[name].values()) for name in CANDIDATES}
    seasons = sorted({str(item["season_start_year"]) for item in cases})
    leagues = sorted({item["league"] for item in cases})
    by_season = {
        year: {name: aggregate(v for (league, y, month), v in accum[name].items() if y == year)
               for name in CANDIDATES}
        for year in seasons}
    by_league = {
        league: {name: aggregate(v for (lg, year, month), v in accum[name].items() if lg == league)
                 for name in CANDIDATES}
        for league in leagues}
    report = {
        "status": "CALENDAR_ABLATION_DIAGNOSTIC_NOT_AUTHENTICATED",
        "model": "M100_HISTORICAL_XG_V1",
        "source_project": "Understat",
        "total_archive_rows": len(raw_rows),
        "evaluated_matches": len(cases),
        "skipped": dict(exclusions),
        "candidates": list(CANDIDATES),
        "overall": overall,
        "by_season": by_season,
        "by_league": by_league,
        "same_fixture_pairing": True,
        "model_market_blend_weight": 0,
        "model_recent_goals_independent_weight": 0,
        "model_lineup_weight": 0,
        "model_injury_weight": 0,
        "venue_diagnostic_is_partial": True,
        "target_score_not_a_feature": True,
        "same_day_history_excluded": True,
        "historical_availability_verified": False,
        "untouched_holdout_verified": False,
        "production_ready": False,
        "warning": "Source was captured after many matches; only historical match-date ordering is guaranteed. These already inspected seasons cannot calibrate and then validate a production improvement."
    }
    if include_cases:
        report["cases"] = cases
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Refuse to overwrite an existing research ablation report")
    raw = args.input.read_bytes()
    records = [json.loads(line) for line in raw.splitlines() if line.strip()]
    report = evaluate_component_ablation(records)
    report["source_archive_sha256"] = hashlib.sha256(raw).hexdigest()
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                      allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "total_archive_rows",
                      "evaluated_matches", "overall", "skipped")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
