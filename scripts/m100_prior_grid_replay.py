"""Fixed historical xG prior-grid replay; NEVER certify forward prediction skill."""
from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import random
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.m100_archive_challenger_benchmark import evaluate_archive, _row, _loss
from historical_model import DEFAULTS, _estimate_prior_xg
from research_dynamic_xg import estimate_dynamic

LEAGUES = ("england_premier_league", "spain_la_liga", "germany_bundesliga",
           "france_ligue_1", "italy_serie_a")
PRIORS = (2.0, 8.0, 16.0)
VARIANTS = ("baseline", "pooled", "time_decay_pooled")
PERIODS = {
    "selection_2024_25": ("2024-08-01", "2025-06-30"),
    "replay_2025_26": ("2025-08-01", "2026-06-30"),
}


def aggregate(results, variant):
    n = sum(r["comparisons"][variant]["matches"] for r in results)
    if n == 0:
        raise ValueError("no_comparable_evaluation_fixtures")
    return {"n": n, **{
        key: round(math.fsum(r["comparisons"][variant][key] *
                              r["comparisons"][variant]["matches"] for r in results) / n, 6)
        for key in ("log_loss", "multiclass_brier", "single_choice_accuracy")
    }}


def paired_followup(rows, *, selected, leagues=LEAGUES, bootstrap_iterations=2000):
    """Paired calendar-day bootstrap after selection (not untouched verification)."""
    try:
        variant, p_str = selected.split("@", 1)
        prior = float(p_str)
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("invalid_selected_candidate") from exc
    if (variant not in ("pooled", "time_decay_pooled") or prior not in PRIORS
            or type(bootstrap_iterations) is not int
            or not 100 <= bootstrap_iterations <= 10000):
        raise ValueError("invalid_selected_candidate_or_bootstrap")
    daily = defaultdict(list)
    seen_ids, seen_fixtures = set(), set()
    for item in rows:
        if item.get("league") not in leagues:
            continue
        row = _row(item)
        day = date.fromisoformat(row["date"])
        if not date(2022, 8, 1) <= day <= date(2026, 6, 30):
            continue
        identity = (row["date"], row["competition"], row["home_team"], row["away_team"])
        if row["match_id"] in seen_ids or identity in seen_fixtures:
            raise ValueError("duplicate_fixture_in_followup_replay")
        seen_ids.add(row["match_id"])
        seen_fixtures.add(identity)
        daily[row["date"]].append(row)
    prior_config = {**DEFAULTS, "shrinkage": prior}
    history = defaultdict(list)
    cases = []
    for day in sorted(daily):
        batch = sorted(daily[day], key=lambda r: r["match_id"])
        for row in batch:
            if not "2025-08-01" <= day <= "2026-06-30":
                continue
            target = {k: row[k] for k in ("match_id", "competition", "date",
                                         "home_team", "away_team")}
            earlier = history[row["competition"]]
            baseline = _estimate_prior_xg(earlier, target, DEFAULTS)
            candidate = estimate_dynamic(
                earlier, target, prior_config,
                opponent_adjustment=False, pooling=True,
                decay=(variant == "time_decay_pooled"))
            if baseline["status"] != "ESTIMATED" or candidate["status"] != "ESTIMATED":
                continue
            actual = "H" if row["home_goals"] > row["away_goals"] else (
                "A" if row["home_goals"] < row["away_goals"] else "D")
            b = _loss(baseline["structural"]["probabilities"], actual)
            c = _loss(candidate["structural"]["probabilities"], actual)
            cases.append({"date": day, "league": row["competition"],
                          "match_id": row["match_id"],
                          "deltas": [c[i] - b[i] for i in range(3)]})
        for row in batch:
            history[row["competition"]].append(
                (date.fromisoformat(day), row["match_id"], row))
    if not cases:
        raise ValueError("empty_paired_followup")
    blocks_by_date = defaultdict(list)
    for case in cases:
        blocks_by_date[case["date"]].append(case["deltas"])
    blocks = list(blocks_by_date.values())
    rng = random.Random(20261026)
    samples = [[], [], []]
    for _ in range(bootstrap_iterations):
        chosen = [blocks[rng.randrange(len(blocks))] for _ in blocks]
        total = sum(len(group) for group in chosen)
        for metric in range(3):
            samples[metric].append(
                math.fsum(vals[metric] for group in chosen for vals in group) / total)
    keys = ("log_loss", "multiclass_brier", "single_choice_accuracy")
    intervals = {}
    for key, values in zip(keys, samples):
        values.sort()
        intervals[key] = [round(values[int(.025 * (len(values) - 1))], 6),
                          round(values[int(.975 * (len(values) - 1))], 6)]
    source_ids = sorted((c["date"], c["league"], c["match_id"]) for c in cases)
    return {
        "same_fixture_paired_count": len(cases),
        "same_day_excluded_from_prior_features": True,
        "selected_candidate": selected,
        "prior_baseline": 8.0,
        "paired_deltas": {
            key: round(math.fsum(c["deltas"][i] for c in cases) / len(cases), 6)
            for i, key in enumerate(keys)
        },
        "calendar_day_block_bootstrap_95pct": intervals,
        "bootstrap_repetitions": bootstrap_iterations,
        "paired_fixture_sha256": hashlib.sha256(
            json.dumps(source_ids, separators=(",", ":")).encode()).hexdigest(),
        "caution": ("Reused retrospectively collected archive; intervals quantify "
                    "sampling variation, not independently authenticated future predictive validity."),
    }


def replay(rows, *, priors=PRIORS, leagues=LEAGUES):
    if not isinstance(rows, list) or not rows:
        raise ValueError("nonempty_historical_archive_required")
    if (not isinstance(priors, tuple) or not priors
            or len(set(priors)) != len(priors)
            or any(type(p) not in (int, float) or not math.isfinite(p)
                   or not 0 < p <= 1000 for p in priors)):
        raise ValueError("invalid_prior_grid")
    if (not isinstance(leagues, tuple) or not leagues
            or len(set(leagues)) != len(leagues)
            or any(x not in LEAGUES for x in leagues)):
        raise ValueError("invalid_league_grid")
    evaluated = {}
    for stage, (begin, end) in PERIODS.items():
        models, counts = {}, {}
        for prior in priors:
            per_league = [evaluate_archive(
                rows, league=league, history_start="2022-08-01",
                evaluation_start=begin, evaluation_end=end,
                max_evaluated=450, variants=VARIANTS, shrinkage=prior)
                for league in leagues]
            identities = {
                r["league"]: {
                    "matches": r["actual_compared_fixtures"],
                    "fixture_identity_sha256": r["evaluated_fixture_id_sha256"],
                } for r in per_league}
            if prior == priors[0]:
                counts = identities
            elif counts != identities:
                raise ValueError("parameter_grid_changed_fixture_identities")
            for variant in VARIANTS:
                models[f"{variant}@{prior:g}"] = aggregate(per_league, variant)
        evaluated[stage] = {
            "sample_counts_by_league": counts,
            "total_matches": sum(x["matches"] for x in counts.values()),
            "models": models,
        }
    candidates = sorted(
        f"{variant}@{prior:g}" for variant in VARIANTS[1:] for prior in priors)
    selected = min(candidates, key=lambda key: (
        evaluated["selection_2024_25"]["models"][key]["log_loss"], key))
    paired = paired_followup(rows, selected=selected, leagues=leagues)
    if paired["same_fixture_paired_count"] != evaluated["replay_2025_26"]["total_matches"]:
        raise ValueError("paired_followup_and_grid_fixture_count_mismatch")
    final = evaluated["replay_2025_26"]["models"]
    baseline = final.get("baseline@8")
    delta = None if baseline is None else {
        k: round(final[selected][k] - baseline[k], 6)
        for k in ("log_loss", "multiclass_brier", "single_choice_accuracy")}
    return {
        "status": "RETROSPECTIVE_PARAM_SELECTION_AND_LATER_REPLAY_ONLY",
        "method": "five_league_earlier_calendar_xg_retrospective_same_fixture_replay",
        "selection_by": "2024_25_minimum_1x2_log_loss_only",
        "selected_research_candidate": selected,
        "selected_candidate_auto_promoted": False,
        "default_model_unchanged": True,
        "model_weights_updated": False,
        "lineup_steps_executed": False,
        "bookmaker_prices_used": False,
        "historical_xg_originally_available_before_each_kickoff_authenticated": False,
        "historical_archive_previously_inspected": True,
        "later_period_is_independently_untouched": False,
        "official_forward_accuracy_certified": False,
        "production_ready": False,
        "selection_and_replay_periods": evaluated,
        "later_selected_minus_default_baseline_if_available": delta,
        "selected_vs_default_paired_followup": paired,
        "interpretation": ("Additional retrospective replay, NOT verified "
                           "independent out-of-sample or live improvement. "
                           "Do not tune production weights or publish official accuracy."),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=Path("data/matches/understat_xg_2018_2026.jsonl"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("output already exists; refusing overwrite")
    raw = args.input.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    report = replay(rows)
    report["archive_sha256"] = hashlib.sha256(raw).hexdigest()
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                                      allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "selected": report["selected_research_candidate"],
        "counts": {k: v["total_matches"] for k, v
                   in report["selection_and_replay_periods"].items()},
        "later_delta": report["later_selected_minus_default_baseline_if_available"],
        "production_ready": report["production_ready"],
    }))


if __name__ == "__main__":
    main()
