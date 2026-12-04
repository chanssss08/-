"""P1.2 calendar-day block uncertainty for fixed paired multi-market experiments.

Research diagnostic only: inspected retrospective archive != independent as-of
source, future holdout, p-value or permission to change live model weights.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import math
import random

METRICS = (
    "log_loss", "multiclass_brier", "single_choice_accuracy",
    "scoreline_log_loss", "over_2_5_brier", "over_3_5_brier", "btts_brier",
    "asian_home_minus_1_brier", "asian_home_minus_0_25_brier",
    "asian_home_plus_0_25_brier", "asian_home_plus_1_brier",
)


def _valid_metric(key, value):
    if type(value) not in (int, float) or not math.isfinite(value):
        return False
    if key in ("log_loss", "scoreline_log_loss"):
        return 0 <= value <= 100
    if key == "single_choice_accuracy":
        # Raw per-match correctness is a binary event, never an aggregate rate.
        return value in (0, 1) and type(value) in (int, float)
    return 0 <= value <= 2


def paired_day_block_intervals(rows, *, reference, candidate, replicates=600,
                               seed=20261110, minimum_fixtures=60,
                               minimum_days=20):
    """Estimate fixture-weighted paired deltas, resampling entire match dates.

    Never discard unmatched or malformed fixtures; caller owns archived data
    provenance, chronological eligibility and predeclared variant policy.
    """
    if (not isinstance(reference, str) or not reference or
            not isinstance(candidate, str) or not candidate or
            reference == candidate):
        raise ValueError("distinct_fixed_variants_required")
    if (type(replicates) is not int or not 200 <= replicates <= 5000 or
            type(seed) is not int or not 0 <= seed <= 2**32 - 1 or
            type(minimum_fixtures) is not int or minimum_fixtures < 60 or
            type(minimum_days) is not int or minimum_days < 20):
        raise ValueError("invalid_predeclared_bootstrap_settings")
    if not isinstance(rows, list) or len(rows) < minimum_fixtures:
        raise ValueError("insufficient_paired_fixtures")
    day_deltas = defaultdict(list)
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"match_id", "date", "per_variant"}:
            raise ValueError("invalid_fixture_score_row")
        match_id, day = row["match_id"], row["date"]
        if (type(match_id) is not str or not match_id.strip() or match_id in seen or
                type(day) is not str):
            raise ValueError("duplicate_or_invalid_fixture_identity")
        seen.add(match_id)
        try:
            parsed = date.fromisoformat(day)
        except ValueError as exc:
            raise ValueError("invalid_calendar_day") from exc
        if parsed.isoformat() != day:
            raise ValueError("noncanonical_calendar_day")
        variants = row["per_variant"]
        if (type(variants) is not dict or
                reference not in variants or candidate not in variants):
            raise ValueError("missing_fixed_comparison_variant")
        for key in (reference, candidate):
            record = variants[key]
            if (type(record) is not dict or set(record) != set(METRICS) or
                    any(not _valid_metric(field, record[field]) for field in METRICS)):
                raise ValueError("missing_or_invalid_complete_market_scores")
        day_deltas[day].append(tuple(
            variants[candidate][field] - variants[reference][field]
            for field in METRICS))
    if len(day_deltas) < minimum_days:
        raise ValueError("insufficient_independent_calendar_blocks")
    daily = []
    for day in sorted(day_deltas):
        values = day_deltas[day]
        daily.append((len(values), tuple(math.fsum(row[i] for row in values)
                                         for i in range(len(METRICS)))))
    total_n = len(rows)
    point = tuple(math.fsum(x[1][i] for x in daily) / total_n
                  for i in range(len(METRICS)))
    rng = random.Random(seed)
    bootstrap = [[] for _ in METRICS]
    for _ in range(replicates):
        draws = [daily[rng.randrange(len(daily))] for _ in range(len(daily))]
        n = sum(count for count, _ in draws)
        for i in range(len(METRICS)):
            bootstrap[i].append(math.fsum(sums[i] for _, sums in draws) / n)
    intervals, estimates, crosses = {}, {}, {}
    for i, field in enumerate(METRICS):
        values = sorted(bootstrap[i])
        low = values[int(.025 * (replicates - 1))]
        high = values[int(.975 * (replicates - 1))]
        intervals[field] = [round(low, 8), round(high, 8)]
        estimates[field] = round(point[i], 8)
        crosses[field] = low <= 0 <= high
    return {
        "status": "PAIRED_CALENDAR_DAY_BLOCK_RESEARCH_UNCERTAINTY_ONLY",
        "reference": reference, "candidate": candidate,
        "fixtures": total_n, "calendar_day_blocks": len(daily),
        "bootstrap_replicates": replicates, "bootstrap_seed": seed,
        "candidate_minus_reference": estimates,
        "descriptive_95pct_intervals": intervals,
        "interval_includes_zero": crosses,
        "all_markets_descriptively_nonworsening": all(
            estimates[field] <= 0 for field in METRICS
            if field != "single_choice_accuracy") and
            estimates["single_choice_accuracy"] >= 0,
        "all_proper_scores_upper_interval_below_zero": all(
            intervals[field][1] < 0 for field in METRICS
            if field != "single_choice_accuracy"),
        "fixture_pairing_enforced": True,
        "calendar_day_block_resampling": True,
        "source_publication_times_authenticated": False,
        "untouched_holdout_verified": False,
        "post_selection_interval_validity_verified": False,
        "model_parameters_changed": False, "model_promoted": False,
        "production_ready": False,
    }
