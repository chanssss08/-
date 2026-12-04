"""Time-cutoff audit of prospective market observations versus frozen M100 research.

Only receipt-bound historical observations available NO LATER THAN the
declared forecast freeze can appear as historical market context. Later
receipts may be counted as excluded evidence but may never be promoted into
the as-of market snapshot. This module never recalculates xG, claims a
bookmaker event-time timestamp, authenticates an upstream publisher, or
issues a bet / market value recommendation.

Both inputs are repository research declarations: there is no external
attestation that the claimed freeze time or capture receipt time is genuine.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from market_validation.common import _instant
from scripts.m100_forward_market_movement_audit import audit as audit_market_ledger

SHA256 = re.compile(r"[0-9a-f]{64}\Z")
FIXTURE_ID = re.compile(r"espn:[a-z]+\.[0-9]+:[0-9]+\Z")
FROZEN_DIR = re.compile(r"m100-[0-9a-f]{32}\Z")
MARKETS = ("moneyline", "pointSpread", "total")
MAX_FIXTURES = 100


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _validate_freeze_index(index):
    if (not isinstance(index, dict)
            or index.get("status") != "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION"
            or index.get("production_ready") is not False
            or index.get("m100_release_gate_remains_closed") is not True
            or index.get("predeclared_untouched_cohort") is not False
            or index.get("auto_scored_matches") != 0
            or not isinstance(index.get("fixtures"), list)
            or len(index["fixtures"]) > MAX_FIXTURES
            or type(index.get("frozen_research_forecasts")) is not int
            or not 0 <= index["frozen_research_forecasts"] <= MAX_FIXTURES
            or type(index.get("planned_fixtures_observed")) is not int
            or index["planned_fixtures_observed"] != len(index["fixtures"])
            or index.get("not_frozen_count") !=
                len(index["fixtures"]) - index["frozen_research_forecasts"]):
        raise ValueError("invalid_frozen_research_index_contract")
    started = _instant(index.get("analysis_run_started_at_utc"))
    collection = _instant(index.get("source_index_collection_started_utc"))
    if started is None or collection is None or collection > started:
        raise ValueError("invalid_or_future_freeze_cutoff")
    if not re.fullmatch(r"[0-9a-f]{40}", str(index.get("model_commit_sha_declared", ""))):
        raise ValueError("missing_model_commit_binding")
    entries = []
    seen = set()
    for row in index["fixtures"]:
        if not isinstance(row, dict):
            raise ValueError("malformed_freeze_fixture")
        match_id = row.get("match_id")
        kickoff = _instant(row.get("espn_kickoff_utc"))
        if (not _nonempty(match_id) or FIXTURE_ID.fullmatch(match_id) is None
                or match_id in seen or kickoff is None
                or row.get("direction") != "NO_CALL"
                or row.get("production_ready") is not False):
            raise ValueError("invalid_or_duplicate_frozen_fixture_identity")
        seen.add(match_id)
        if row.get("status") == "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY":
            if (row.get("real_forecast_frozen") is not True
                    or not started < kickoff
                    or not _nonempty(row.get("research_archive"))
                    or FROZEN_DIR.fullmatch(row["research_archive"]) is None
                    or SHA256.fullmatch(str(row.get("manifest_sha256"))) is None):
                raise ValueError("frozen_forecast_not_strictly_before_kickoff_or_unbound")
            entries.append({"match_id": match_id,
                            "kickoff": kickoff,
                            "manifest_sha256": row["manifest_sha256"]})
        elif row.get("status") != "NOT_FROZEN":
            raise ValueError("unsupported_frozen_fixture_status")
    if len(entries) != index["frozen_research_forecasts"]:
        raise ValueError("frozen_fixture_count_disagrees_with_index")
    return started, entries


def audit_asof(ledger, freeze_index):
    """Separate pre-freeze from post-freeze local captures with exact IDs.

    No captured quote can contribute to a frozen-model market comparison
    unless its local receipt is <= the declared freeze timestamp. A future
    receipt is NEVER promoted to an earlier forecast. This is observational
    context only: M100's independent xG model is not re-run or reweighted.
    """
    prior = audit_market_ledger(ledger)
    if (prior.get("production_ready") is not False
            or prior.get("bookmaker_quote_clock_authenticated") is not False
            or prior.get("original_raw_response_bytes_rechecked") is not False):
        raise ValueError("unexpected_market_ledger_promotion")
    cutoff, fixtures = _validate_freeze_index(freeze_index)
    observed = defaultdict(list)
    for row in ledger["observations"]:
        observed[row["fixture_id"]].append(row)
    result_fixtures = []
    pre_all = post_all = 0
    with_prior = with_post = 0
    for fixture in sorted(fixtures, key=lambda r: r["match_id"]):
        mid, kickoff = fixture["match_id"], fixture["kickoff"]
        before, after = defaultdict(list), defaultdict(list)
        for row in observed.get(mid, []):
            if _instant(row["kickoff_utc"]) != kickoff:
                raise ValueError("market_fixture_kickoff_disagrees_with_frozen_target")
            receipt = _instant(row["capture_retrieved_at_utc"])
            # The underlying ledger auditor already validates every receipt
            # against the fixture kickoff, prices, hash and source identity.
            group = (row["market_type"], row["bookmaker_provider_id"])
            (before if receipt <= cutoff else after)[group].append(row)
        earlier = sum(len(x) for x in before.values())
        later = sum(len(x) for x in after.values())
        pre_all += earlier
        post_all += later
        with_prior += earlier > 0
        with_post += later > 0
        selections = []
        for (market, provider), rows in sorted(before.items()):
            rows.sort(key=lambda r: _instant(r["capture_retrieved_at_utc"]))
            earliest, latest = rows[0], rows[-1]
            sels = {
                "market_type": market,
                "aggregator_exposed_provider_id": provider,
                "local_captures_no_later_than_freeze": len(rows),
                "earliest_local_capture_utc": _instant(
                    earliest["capture_retrieved_at_utc"]).isoformat(),
                "latest_local_capture_utc": _instant(
                    latest["capture_retrieved_at_utc"]).isoformat(),
                "asof_latest_observation_sha256": latest["observation_sha256"],
                "asof_latest_raw_body_sha256": latest["raw_body_sha256"],
                "asof_latest_receipt_sha256": latest["receipt_sha256"],
                "asof_latest_decimal_prices": latest["extracted_decimal_prices"],
                "asof_latest_side_lines": latest["extracted_side_lines"],
                "bookmaker_quote_publication_authenticated": False,
                "actual_opening_or_closing_verified": False,
                "source_independence_verified": False,
                "production_eligible": False,
            }
            # Even when two valid local receipts are present, they are not
            # independently authenticated bookmaker market movement.
            if len(rows) > 1:
                sels["first_asof_observation_sha256"] = earliest["observation_sha256"]
                sels["first_asof_decimal_prices"] = earliest["extracted_decimal_prices"]
            selections.append(sels)
        result_fixtures.append({
            "match_id": mid,
            "frozen_manifest_sha256": fixture["manifest_sha256"],
            "frozen_before_kickoff": True,
            "asof_local_receipts": earlier,
            "excluded_later_local_receipts": later,
            "market_groups_with_asof_receipts": len(selections),
            "status": ("ASOF_LOCAL_RECEIPT_CONTEXT_UNAUTHENTICATED" if selections
                       else "NO_MARKET_OBSERVATION_AVAILABLE_AT_FREEZE"),
            "asof_market_observations": selections,
            "production_ready": False,
        })
    return {
        "status": "ASOF_MARKET_SNAPSHOT_RESEARCH_NOT_AUTHENTICATED",
        "forecast_freeze_declared_at_utc": cutoff.isoformat(),
        "frozen_research_fixtures": len(fixtures),
        "frozen_fixtures_with_asof_market_evidence": with_prior,
        "frozen_fixtures_without_asof_market_evidence": len(fixtures) - with_prior,
        "frozen_fixtures_with_later_excluded_receipts": with_post,
        "asof_local_receipts": pre_all,
        "excluded_later_local_receipts": post_all,
        "total_ledger_observations_validated": prior["observations_checked"],
        "fixtures": result_fixtures,
        "market_period_verified": False,
        "historical_bookmaker_timestamps_authenticated": False,
        "upstream_bookmaker_independence_verified": False,
        "raw_original_capture_bytes_rechecked_by_this_module": False,
        "untouched_out_of_sample": False,
        "production_ready": False,
        "interpretation": (
            "Only previously recorded LOCAL receipt prices observed no later than "
            "the declared research forecast time are shown as retrospective context; "
            "later captures are counted but never exposed as if available then. "
            "These declarations are NOT authenticated official bookmaker "
            "opening/live/closing odds or model value / realized ROI."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--freeze-index", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("refusing_to_overwrite_asof_evidence_report", file=sys.stderr)
        return 2
    try:
        source_bytes = args.ledger.read_bytes()
        index_bytes = args.freeze_index.read_bytes()
        result = audit_asof(json.loads(source_bytes), json.loads(index_bytes))
        result["ledger_sha256"] = hashlib.sha256(source_bytes).hexdigest()
        result["freeze_index_sha256"] = hashlib.sha256(index_bytes).hexdigest()
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({key: result[key] for key in (
            "status", "frozen_research_fixtures",
            "frozen_fixtures_with_asof_market_evidence",
            "asof_local_receipts", "excluded_later_local_receipts",
            "production_ready")}))
        return 0
    except (ValueError, TypeError, OSError, KeyError, OverflowError) as exc:
        print("ASOF_MARKET_AUDIT_BLOCKED: " + str(exc)[:240], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
