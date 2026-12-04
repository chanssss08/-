"""Conservative historical result/xG discrepancy triage (never auto-join).

Two source archives can disagree about dates (timezone, postponements, resumed
matches). Match names and score can suggest identity but do not authenticate xG
measurements, their historical publish time or the correct end-of-match time.
This function audits *all* unmatched results without rewriting either archive.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
import math

try:
    from .import_understat_xg import norm_team
except ImportError:
    from import_understat_xg import norm_team


def fixture_key(row):
    return (row.get("league"),
            str(row.get("date", ""))[:10],
            norm_team(row.get("home_team")), norm_team(row.get("away_team")))


def _score(row):
    vals = [row.get("home_goals"), row.get("away_goals")]
    if any(type(v) is bool for v in vals):
        return None
    try:
        if any(isinstance(v, float) and not v.is_integer() for v in vals):
            return None
        out = tuple(int(x) for x in vals)
    except (ValueError, TypeError, OverflowError):
        return None
    return out if all(0 <= x <= 50 for x in out) else None


def _source_xg_valid(row):
    return (all(type(row.get(k)) in (int, float)
                and math.isfinite(row[k]) and 0 <= row[k] <= 20
                for k in ("home_xg", "away_xg"))
            and isinstance(row.get("source_match_id"), str)
            and bool(row["source_match_id"].strip())
            and isinstance(row.get("source_url"), str)
            and row["source_url"].startswith("https://"))


def triage_unmatched(results, xg_rows, *, max_calendar_days=21):
    """Full-batch diagnostics; no new joined/training rows are emitted.

    Date offsets <= 1 day with uniquely matching names + exact final score +
    unique source fixture are labeled strong candidates, NOT verified matches.
    Offsets > 1 day are manual-review candidates even when the score agrees:
    postponed or resumed fixtures must not leak a final-match xG value into
    history before the *actual completion date*.
    """
    if (not isinstance(results, list) or not isinstance(xg_rows, list)
            or type(max_calendar_days) is not int
            or not 1 <= max_calendar_days <= 31):
        raise ValueError("invalid_discrepancy_input")
    by_xg = defaultdict(list)
    by_results = defaultdict(list)
    by_identity_xg = defaultdict(list)
    by_identity_results = defaultdict(list)
    for r in results:
        if not isinstance(r, dict):
            raise ValueError("invalid_result_row")
        key = fixture_key(r)
        by_results[key].append(r)
        by_identity_results[(key[0], key[2], key[3])].append(r)
    for x in xg_rows:
        if not isinstance(x, dict):
            raise ValueError("invalid_xg_row")
        key = fixture_key(x)
        by_xg[key].append(x)
        by_identity_xg[(key[0], key[2], key[3])].append(x)
    dup_r = sorted(repr(k) for k, v in by_results.items() if len(v) > 1)
    dup_x = sorted(repr(k) for k, v in by_xg.items() if len(v) > 1)
    if dup_r or dup_x:
        return {"status": "BLOCKED_DUPLICATE_FIXTURES", "production_ready": False,
                "duplicate_results": dup_r, "duplicate_xg": dup_x,
                "matches_auto_joined": 0, "review_items": []}
    exact = sum(len(by_results[key]) for key in by_results if key in by_xg)
    unpaired = [r for r in results if fixture_key(r) not in by_xg]
    remaining_xg = {id(x) for key, items in by_xg.items()
                    if key not in by_results for x in items}
    counts = Counter()
    proposals = []
    for r in sorted(unpaired, key=lambda x: (str(x.get("date")), str(x.get("match_id")))):
        key = fixture_key(r)
        row_id = r.get("match_id")
        try:
            d = date.fromisoformat(key[1])
        except ValueError:
            d = None
        options = []
        if d is not None:
            for x in by_identity_xg[(key[0], key[2], key[3])]:
                if id(x) not in remaining_xg:
                    continue
                xkey = fixture_key(x)
                try:
                    xd = date.fromisoformat(xkey[1])
                except ValueError:
                    continue
                offset = (xd - d).days
                if 1 <= abs(offset) <= max_calendar_days:
                    options.append((x, offset))
        score_r = _score(r)
        candidates = []
        for x, offset in options:
            score_x = _score(x)
            score_match = score_r is not None and score_x is not None and score_r == score_x
            candidates.append({
                "xg_source_match_id": x.get("source_match_id"),
                "xg_match_date": fixture_key(x)[1],
                "date_offset_days": offset,
                "score_match": score_match,
                "result_score": list(score_r) if score_r is not None else None,
                "source_score": list(score_x) if score_x is not None else None,
                "source_xg_metadata_valid": _source_xg_valid(x),
                "source_url": x.get("source_url"),
                "source_match_identity_unique":
                    len(options) == 1,
            })
        valid = [x for x in candidates if x["score_match"] and x["source_xg_metadata_valid"]]
        identity_unique = True
        if d is not None:
            near_result_rows = 0
            for other in by_identity_results[(key[0], key[2], key[3])]:
                try:
                    if abs((date.fromisoformat(fixture_key(other)[1]) - d).days) <= max_calendar_days:
                        near_result_rows += 1
                except ValueError:
                    continue
            identity_unique = near_result_rows == 1
        if not options:
            status = "UNRESOLVED_NO_NEARBY_SOURCE_MATCH"
        elif len(valid) != 1 or len(options) != 1 or not identity_unique:
            status = "REVIEW_AMBIGUOUS_OR_SCORE_CONFLICT"
        elif abs(valid[0]["date_offset_days"]) > 1:
            status = "REVIEW_POSTPONED_OR_DATE_GAP"
        else:
            status = "STRONG_ONE_DAY_SCORE_MATCH_NOT_JOINED"
        counts[status] += 1
        proposals.append({
            "result_match_id": row_id,
            "result_date": key[1],
            "league": key[0],
            "home_team": r.get("home_team"),
            "away_team": r.get("away_team"),
            "status": status,
            "candidates": candidates,
            "model_join_allowed": False,
            "historical_availability_authenticated": False,
        })
    return {
        "status": "TRIAGE_ONLY_NOT_AUTHENTICATED",
        "production_ready": False,
        "result_rows": len(results),
        "xg_rows": len(xg_rows),
        "exact_fixture_matches": exact,
        "unmatched_result_rows": len(unpaired),
        "triage_counts": dict(sorted(counts.items())),
        "matches_auto_joined": 0,
        "potential_score_crosschecked": counts["STRONG_ONE_DAY_SCORE_MATCH_NOT_JOINED"],
        "review_items": proposals,
        "warning": "This is not permission to join or backfill prior-match xG. Date, source measurement, completed status, publication time, and independent fixture identity must be authenticated before model promotion.",
    }
