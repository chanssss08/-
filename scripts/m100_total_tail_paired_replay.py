"""M100 whole-history total-goal tail paired calendar replay (research only)."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
import math
from collections import Counter, defaultdict
from datetime import date

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from historical_model import DEFAULTS, _estimate_prior_xg
from scripts.m100_archive_challenger_benchmark import _row
from m100_goal_tail_stress import total_goal_distribution

SCENARIOS = {"independent_poisson_reference": 0.0,
             "shared_tempo_d0_10": 0.10,
             "shared_tempo_d0_20": 0.20}

LEAGUES = ("england_premier_league", "france_ligue_1",
           "germany_bundesliga", "italy_serie_a", "spain_la_liga")
EVENTS = ("zero", "zero_one", "two_three", "four_plus",
          "six_plus", "eight_plus", "over_2_5", "over_3_5", "over_5_5")


def _date(value):
    if not isinstance(value, str):
        raise ValueError("date required")
    d = date.fromisoformat(value)
    if d.isoformat() != value:
        raise ValueError("noncanonical date")
    return d


def grade_total(mean, actual):
    """Same observed regulation goals, three fixed total-goal scenarios."""
    if type(actual) is not int or not 0 <= actual <= 100:
        raise ValueError("invalid total goal result")
    out = {}
    for name, dispersion in SCENARIOS.items():
        d = total_goal_distribution(mean, tempo_dispersion=dispersion)
        probabilities = [d["exact_0_through_7"][str(i)] for i in range(8)]
        probabilities.append(d["tail_probabilities"]["8plus"])
        if abs(math.fsum(probabilities) - 1) > 5e-8:
            raise ValueError("nonconserved 0-7,8+ category mass")
        events = {
            "zero": (probabilities[0], actual == 0),
            "zero_one": (d["probability_0_or_1"], actual <= 1),
            "two_three": (d["probability_2_or_3"], 2 <= actual <= 3),
            "four_plus": (d["probability_4plus"], actual >= 4),
            "six_plus": (d["tail_probabilities"]["6plus"], actual >= 6),
            "eight_plus": (d["tail_probabilities"]["8plus"], actual >= 8),
            "over_2_5": (d["half_goal_line_probabilities"]["2.5"]["over"], actual >= 3),
            "over_3_5": (d["half_goal_line_probabilities"]["3.5"]["over"], actual >= 4),
            "over_5_5": (d["half_goal_line_probabilities"]["5.5"]["over"], actual >= 6),
        }
        ix = min(actual, 8)
        out[name] = {
            "category_log_loss": -math.log(max(probabilities[ix], 1e-15)),
            "category_brier": math.fsum((p - int(i == ix))**2
                                        for i, p in enumerate(probabilities)),
            "events": {k: {
                "p": events[k][0], "actual": int(events[k][1]),
                "brier": (events[k][0] - int(events[k][1]))**2}
                for k in EVENTS},
        }
    return out


def aggregate(cases, candidate):
    if not cases:
        return None
    n = len(cases)
    scores = [row["scores"][candidate] for row in cases]
    summary = {
        field: round(math.fsum(s[field] for s in scores)/n, 8)
        for field in ("category_log_loss", "category_brier")}
    for event in EVENTS:
        estimated = math.fsum(s["events"][event]["p"] for s in scores)/n
        observed = math.fsum(s["events"][event]["actual"] for s in scores)/n
        summary[event] = {
            "forecast_probability": round(estimated, 8),
            "actual_frequency": round(observed, 8),
            "forecast_minus_actual": round(estimated-observed, 8),
            "brier": round(math.fsum(s["events"][event]["brier"]
                                     for s in scores)/n, 8)}
    return {"matches": n, **summary}


def paired_day_ci(cases, challenger, metric, *, repetitions=400):
    """Fixed-seed calendar-day-block bootstrap; not independent validation."""
    days = defaultdict(list)
    for r in cases:
        days[r["date"]].append(
            r["scores"][challenger][metric] -
            r["scores"]["independent_poisson_reference"][metric])
    blocks = list(days.values())
    if len(blocks) < 2:
        return None
    rng = random.Random(20261105)
    estimates = []
    for _ in range(repetitions):
        sampled = [blocks[rng.randrange(len(blocks))] for _ in blocks]
        estimates.append(math.fsum(x for b in sampled for x in b) /
                         sum(len(b) for b in sampled))
    estimates.sort()
    return [round(estimates[int(.025*(repetitions-1))], 8),
            round(estimates[int(.975*(repetitions-1))], 8)]


def _paired_summary(cases):
    scores = {k: aggregate(cases, k) for k in SCENARIOS}
    base = scores["independent_poisson_reference"]
    comparisons = {}
    for candidate in SCENARIOS:
        if candidate == "independent_poisson_reference":
            continue
        challenger = scores[candidate]
        comparisons[candidate] = {
            "same_fixture_count": len(cases),
            "candidate_minus_original_category_log_loss":
                round(challenger["category_log_loss"]-base["category_log_loss"], 8),
            "candidate_minus_original_category_brier":
                round(challenger["category_brier"]-base["category_brier"], 8),
            "candidate_minus_original_4plus_brier":
                round(challenger["four_plus"]["brier"]-base["four_plus"]["brier"], 8),
            "candidate_minus_original_8plus_brier":
                round(challenger["eight_plus"]["brier"]-base["eight_plus"]["brier"], 8),
            "calendar_day_bootstrap_95pct_category_log_loss_delta":
                paired_day_ci(cases, candidate, "category_log_loss"),
            "candidate_auto_selected": False,
        }
    return {"scenarios": scores, "paired_comparisons": comparisons}


def evaluate_archive_tails(records, *, leagues=LEAGUES,
                           history_start="2018-08-01",
                           evaluation_start="2023-08-01",
                           evaluation_end="2026-07-31"):
    """All eligible fixture dates, not a hand-picked batch."""
    if (not isinstance(records, list) or not records
            or not isinstance(leagues, (tuple, list)) or not leagues
            or len(set(leagues)) != len(leagues)
            or any(x not in LEAGUES for x in leagues)):
        raise ValueError("invalid_archive_or_leagues")
    start = _date(history_start)
    split = _date(evaluation_start)
    end = _date(evaluation_end)
    if not start < split <= end:
        raise ValueError("invalid_calendar_split")
    daily = {league: defaultdict(list) for league in leagues}
    identifiers, identities = set(), set()
    input_count = Counter()
    for item in records:
        if not isinstance(item, dict):
            raise ValueError("invalid_archive_row")
        if item.get("league") not in daily:
            continue
        row = _row(item)
        key = (row["competition"], row["date"],
               row["home_team"], row["away_team"])
        if row["match_id"] in identifiers or key in identities:
            raise ValueError("duplicate_understat_fixture")
        identifiers.add(row["match_id"])
        identities.add(key)
        if start <= _date(row["date"]) <= end:
            daily[row["competition"]][row["date"]].append(row)
            input_count[row["competition"]] += 1

    cases, excluded = [], Counter()
    for league in leagues:
        previous = []
        for day in sorted(daily[league]):
            batch = sorted(daily[league][day], key=lambda r: r["match_id"])
            if _date(day) >= split:
                for row in batch:
                    # Only previous calendar-day measured xG is eligible.
                    # The target's goals and xG are never model features.
                    target = {k: row[k] for k in (
                        "match_id", "competition", "date",
                        "home_team", "away_team")}
                    model = _estimate_prior_xg(previous, target, dict(DEFAULTS))
                    if model["status"] != "ESTIMATED":
                        excluded["insufficient_prior_measured_xg"] += 1
                        continue
                    h, a = model["home"], model["away"]
                    if (type(h) not in (int, float)
                            or type(a) not in (int, float)
                            or not math.isfinite(h+a)
                            or not (0 <= h <= 8 and 0 <= a <= 8)):
                        excluded["out_of_bounds_model_goal_mean"] += 1
                        continue
                    total = row["home_goals"]+row["away_goals"]
                    cases.append({"date": day, "league": league,
                                  "match_id": row["match_id"],
                                  "actual_total_goals": total,
                                  "scores": grade_total(h+a, total)})
            # All of today's fixtures are inserted only AFTER today's
            # entire prospective case batch has been evaluated.
            previous.extend((_date(day), r["match_id"], r) for r in batch)
    if not cases:
        raise ValueError("no_eligible_calendar_prior_results")

    cases.sort(key=lambda c: (c["date"], c["league"], c["match_id"]))
    full = _paired_summary(cases)
    per_league = {}
    for league in leagues:
        subset = [c for c in cases if c["league"] == league]
        per_league[league] = _paired_summary(subset) if subset else None
    per_year = {}
    for year in sorted({c["date"][:4] for c in cases}):
        per_year[year] = _paired_summary(
            [c for c in cases if c["date"].startswith(year)])
    identity = [(c["date"], c["league"], c["match_id"]) for c in cases]
    digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False,
                           separators=(",", ":")).encode("utf-8")).hexdigest()

    return {
        "status": "FULL_ARCHIVE_TOTAL_GOAL_TAIL_RESEARCH_ONLY",
        "source_archive_record_count": len(records),
        "source_period_fixture_count_by_league": dict(input_count),
        "scored_distinct_fixture_count": len(cases),
        "excluded_by_reason": dict(excluded),
        "evaluated_fixture_membership_sha256": digest,
        "leagues": list(leagues),
        "history_start": history_start,
        "evaluation_start": evaluation_start,
        "evaluation_end": evaluation_end,
        "all_calendar_prior_eligible_fixtures_used": True,
        "fixed_match_batch_limit_used": False,
        "same_fixture_set_for_all_scenarios": True,
        "same_day_xg_and_results_excluded_from_features": True,
        "overall": full,
        "by_league": per_league,
        "by_calendar_year": per_year,
        "predeclared_dispersions": dict(SCENARIOS),
        "one_x_two_probabilities_unchanged": True,
        "asian_handicap_unchanged": True,
        "btts_unchanged": True,
        "historical_original_publication_clocks_authenticated": False,
        "untouched_prospective_holdout_verified": False,
        "parameters_refitted_or_promoted": False,
        "production_ready": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(
        "data/matches/understat_xg_2018_2026.jsonl"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--league", action="append", choices=LEAGUES)
    parser.add_argument("--history-start", default="2018-08-01")
    parser.add_argument("--evaluation-start", default="2023-08-01")
    parser.add_argument("--evaluation-end", default="2026-07-31")
    args = parser.parse_args(argv)
    if args.output.exists():
        print("REFUSE_TO_OVERWRITE_EXISTING_TAIL_REPLAY", file=sys.stderr)
        return 2
    try:
        original = args.input.read_bytes()
        records = [json.loads(line) for line in original.splitlines()
                   if line.strip()]
        report = evaluate_archive_tails(
            records,
            leagues=tuple(args.league) if args.league else LEAGUES,
            history_start=args.history_start,
            evaluation_start=args.evaluation_start,
            evaluation_end=args.evaluation_end)
        report["original_archive_file_sha256"] = hashlib.sha256(original).hexdigest()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, ensure_ascii=False,
                      allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("TOTAL_TAIL_ARCHIVE_REPLAY_BLOCKED:" + str(exc)[:260],
              file=sys.stderr)
        return 2
    print(json.dumps({
        "status": report["status"],
        "scored_distinct_fixture_count": report["scored_distinct_fixture_count"],
        "excluded_by_reason": report["excluded_by_reason"],
        "production_ready": False,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
