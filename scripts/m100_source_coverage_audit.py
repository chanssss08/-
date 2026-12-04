"""Strict current-batch M100 source/forecast coverage audit.

Counts are fixture-identity matched, not ledger-row totals. Does not score
matches, authenticate publisher clocks, infer opening/closing odds, calibrate
forecast weights or merge with a distinct postmatch research cohort.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from market_validation.common import _instant

VALID_MARKETS = ("moneyline", "pointSpread", "total")
FROZEN = "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"
VERSION = "M100_SOURCE_COVERAGE_AUDIT_V1"


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def audit(index_bytes, frozen_bytes, market_bytes, injury_bytes, raw_audit_bytes,
          *, as_of_utc):
    blockers = []
    stamp = _instant(as_of_utc)
    if stamp is None:
        raise ValueError("as_of_utc must have a timezone")
    docs = []
    for label, value in zip(("fixture", "frozen", "market", "injury", "raw"),
                            (index_bytes, frozen_bytes, market_bytes,
                             injury_bytes, raw_audit_bytes)):
        try:
            obj = json.loads(value)
            if not isinstance(obj, dict):
                raise ValueError("not an object")
            docs.append(obj)
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            raise ValueError("invalid_" + label + "_JSON") from exc
    fixture, frozen, market, injury, raw = docs
    fixtures, forecasts, observations = (
        fixture.get("fixtures"), frozen.get("fixtures"), market.get("observations"))
    if not all(isinstance(x, list) for x in
               (fixtures, forecasts, observations)):
        raise ValueError("fixture/frozen/market arrays required")
    if (fixture.get("production_ready") is not False
            or frozen.get("production_ready") is not False
            or market.get("production_ready") is not False
            or injury.get("production_ready") is not False
            or raw.get("production_ready") is not False):
        blockers.append("upstream_production_status_not_research_only")
    if (fixture.get("scheduled_fixtures_observed") != len(fixtures)
            or frozen.get("planned_fixtures_observed") != len(fixtures)):
        blockers.append("fixture_count_mismatch")
    digest = sha(index_bytes)
    if any(x != digest for x in (
            frozen.get("fixture_index_sha256"),
            market.get("current_forward_index_sha256"),
            injury.get("forward_fixture_index_sha256"),
            raw.get("source_index_sha256"))):
        blockers.append("source_fixture_index_digest_mismatch")
    if frozen.get("source_index_collection_started_utc") != fixture.get("collection_started_utc"):
        blockers.append("frozen_source_index_collection_time_mismatch")
    if not isinstance(fixture.get("collection_started_utc"), str):
        blockers.append("fixture_source_collection_time_missing")
    index = {}
    for row in fixtures:
        if not isinstance(row, dict):
            blockers.append("fixture_row_not_object")
            continue
        mid, kickoff = row.get("match_id"), _instant(row.get("kickoff_utc"))
        if not isinstance(mid, str) or not mid.startswith("espn:") or kickoff is None:
            blockers.append("invalid_fixture_identity_or_kickoff")
            continue
        if mid in index:
            blockers.append("duplicate_fixture_id")
        home, away = row.get("home_team"), row.get("away_team")
        if (not isinstance(home, dict) or not isinstance(away, dict)
                or not all(isinstance(t.get("id"), str) and t["id"].isdigit()
                           for t in (home, away))
                or home["id"] == away["id"]):
            blockers.append("invalid_fixture_home_away_team_ids")
        index[mid] = row
    forecast_ids, statuses, detailed_reasons = set(), Counter(), Counter()
    for item in forecasts:
        if not isinstance(item, dict):
            blockers.append("frozen_status_row_not_object")
            continue
        mid = item.get("match_id")
        if mid not in index:
            blockers.append("frozen_fixture_not_in_exact_source_batch")
        if mid in forecast_ids:
            blockers.append("duplicate_frozen_fixture_id")
        forecast_ids.add(mid)
        if mid in index and item.get("espn_kickoff_utc") != index[mid].get("kickoff_utc"):
            blockers.append("frozen_kickoff_differs_from_source")
        status = item.get("status")
        if status not in (FROZEN, "NOT_FROZEN"):
            blockers.append("unknown_or_missing_frozen_fixture_status")
        else:
            statuses[status] += 1
        reason = item.get("reason")
        if status == FROZEN:
            detailed_reasons[FROZEN] += 1
            if reason is not None or item.get("real_forecast_frozen") is not True:
                blockers.append("frozen_research_status_and_source_record_disagree")
        elif status == "NOT_FROZEN":
            if not isinstance(reason, str) or not reason.strip():
                blockers.append("unfrozen_fixture_requires_explicit_reason")
            else:
                detailed_reasons[reason] += 1
        if item.get("production_ready") is not False or item.get("direction") != "NO_CALL":
            blockers.append("unauthorized_frozen_prediction_or_production")
    if forecast_ids != set(index):
        blockers.append("frozen_fixture_set_not_equal_to_source_fixture_set")
    recorded_reasons = frozen.get("reason_counts")
    if (not isinstance(recorded_reasons, dict)
            or any(type(n) is not int or n < 0 for n in recorded_reasons.values())
            or dict(detailed_reasons) != recorded_reasons):
        blockers.append("frozen_reason_breakdown_disagrees_with_per_fixture_sources")
    if (sum(statuses.values()) != len(index)
            or statuses.get(FROZEN, 0) != frozen.get("frozen_research_forecasts")
            or len(index)-statuses.get(FROZEN, 0) != frozen.get("not_frozen_count")):
        blockers.append("frozen_research_summary_count_mismatch")
    raw_claims = raw.get("byte_bound_fixtures")
    if (raw_claims != len(index)
            or raw.get("fixture_count") != len(index)
            or raw.get("status") != "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED"
            or raw.get("issues")):
        blockers.append("original_fixture_source_byte_audit_missing_or_incomplete")
    if market.get("observations_total") != len(observations):
        blockers.append("market_ledger_observation_count_mismatch")
    if (market.get("status") != "CAPTURED_MARKET_OBSERVATIONS_UNAUTHENTICATED"
            or market.get("true_opening_latest_quote_verified") is not False
            or market.get("independent_bookmaker_consensus_verified") is not False):
        blockers.append("market_ledger_claims_unexpected_authenticated_state")
    # Each ledger may include older unrelated batches. Match CURRENT index IDs.
    counted = defaultdict(set)
    matched_observations, late_captures, malformed = 0, 0, 0
    for obs in observations:
        if not isinstance(obs, dict):
            malformed += 1
            continue
        mid = obs.get("fixture_id")
        if mid not in index:
            continue
        matched_observations += 1
        row = index[mid]
        if (obs.get("kickoff_utc") != row.get("kickoff_utc")
                or obs.get("home_team_id") != row.get("home_team", {}).get("id")
                or obs.get("away_team_id") != row.get("away_team", {}).get("id")):
            blockers.append("market_observation_fixture_identity_conflict:" + mid)
            continue
        date = _instant(obs.get("capture_retrieved_at_utc"))
        kickoff = _instant(row["kickoff_utc"])
        if date is None or date >= kickoff:
            late_captures += 1
            continue
        market_type = obs.get("market_type")
        if market_type not in VALID_MARKETS:
            blockers.append("unknown_market_type_for_batch_fixture:" + mid)
            continue
        counted[mid].add(market_type)
    if malformed:
        blockers.append("malformed_price_ledger_rows")
    if late_captures:
        blockers.append("post_kickoff_market_captures_must_not_be_counted")
    injury_counts = injury.get("payload_state_counts")
    if (not isinstance(injury_counts, dict)
            or any(type(n) is not int or n < 0 for n in injury_counts.values())
            or sum(injury_counts.values()) != injury.get("captured_raw_responses")):
        blockers.append("injury_raw_payload_states_do_not_match_capture_count")
    if (injury.get("status") != "INJURY_SOURCE_RAW_CAPTURED_NOT_VALIDATED"
            or injury.get("lineups_requested_or_required") is not False
            or injury.get("roster_player_id_binding_verified") is not False):
        blockers.append("injury_ledger_unexpected_validated_or_lineup_requirement")
    if any(x.get("production_ready") is True for x in fixtures if isinstance(x, dict)):
        blockers.append("fixture_research_production_status_invalid")
    future = sorted(mid for mid, row in index.items()
                    if _instant(row.get("kickoff_utc")) > stamp)
    markets = {name: sum(name in counted[mid] for mid in index)
               for name in VALID_MARKETS}
    all_three = sum(all(name in counted[mid] for name in VALID_MARKETS)
                    for mid in index)
    leagues = {}
    for mid in sorted(index):
        league = mid.split(":")[1]
        league_rows = leagues.setdefault(league, {
            "observed_fixtures": 0,
            "research_frozen": 0,
            "source_bound_market_triplet_fixture": 0,
            "future_at_asof": 0})
        league_rows["observed_fixtures"] += 1
        league_rows["research_frozen"] += int(next(
            (x.get("status") == FROZEN for x in forecasts
             if isinstance(x, dict) and x.get("match_id") == mid), False))
        league_rows["source_bound_market_triplet_fixture"] += int(
            len(counted[mid]) == 3)
        league_rows["future_at_asof"] += int(mid in future)
    return {
        "audit_version": VERSION,
        "status": "SOURCE_COVERAGE_STRUCTURE_BLOCKED" if blockers
                  else "RESEARCH_SOURCE_COVERAGE_DESCRIPTIVE_ONLY",
        "as_of_utc": stamp.isoformat().replace("+00:00", "Z"),
        "source_fixture_index_sha256": digest,
        "raw_byte_audit_file_sha256": sha(raw_audit_bytes),
        "market_ledger_file_sha256": sha(market_bytes),
        "injury_summary_file_sha256": sha(injury_bytes),
        "frozen_research_file_sha256": sha(frozen_bytes),
        "fixture_count": len(index),
        "future_kickoffs_remaining": len(future),
        "future_match_ids": future,
        "research_frozen": statuses.get(FROZEN, 0),
        "research_unfrozen": len(index)-statuses.get(FROZEN, 0),
        "research_status_counts": dict(sorted(statuses.items())),
        "research_reason_counts": dict(sorted(detailed_reasons.items())),
        "market_observations_matching_batch": matched_observations,
        "pre_kickoff_market_fixture_coverage": markets,
        "all_three_market_fixture_count": all_three,
        "historical_opening_closing_odds_verified": False,
        "independent_publisher_quote_timestamps_verified": False,
        "injury_raw_responses_captured": injury.get("captured_raw_responses"),
        "injury_verified_records_for_model": injury.get("verified_injury_records_for_model"),
        "lineups_required": False,
        "by_league": leagues,
        "blockers": sorted(set(blockers)),
        "full_research_cohort_scored_or_validated": False,
        "independent_holdout_authenticated": False,
        "source_provider_authenticated": False,
        "prediction_accuracy_updated": False,
        "model_weights_modified": False,
        "production_ready": False,
        "interpretation": (
            "Exact same latest fixture batch only. Counts are source observations "
            "and research freeze coverage, not proven provider quote clocks, "
            "calibrated prediction quality, win rate or ROI. An earlier distinct "
            "prospective outcome cohort must never be added to this denominator.")
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-root", type=Path, default=Path("data/matches"))
    p.add_argument("--as-of", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    if args.output.exists():
        print("COVERAGE_OUTPUT_ALREADY_EXISTS", file=sys.stderr)
        return 2
    paths = (
        "m100_forward_fixture_index.json",
        "m100_forward_frozen_research_index.json",
        "m100_forward_market_observation_ledger.json",
        "m100_forward_injury_capture_summary.json",
        "m100_forward_fixture_raw_audit.json",
    )
    try:
        payloads = [(args.data_root / name).read_bytes() for name in paths]
        result = audit(*payloads, as_of_utc=args.as_of)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False, allow_nan=False)
            f.write("\n")
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        print("COVERAGE_AUDIT_BLOCKED:" + str(exc)[:350], file=sys.stderr)
        return 2
    print(json.dumps({k: result[k] for k in (
        "status", "fixture_count", "future_kickoffs_remaining",
        "research_frozen", "research_unfrozen",
        "all_three_market_fixture_count", "blockers")},
        indent=2, ensure_ascii=False))
    return int(bool(result["blockers"]))


if __name__ == "__main__":
    raise SystemExit(main())
