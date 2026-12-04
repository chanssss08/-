"""M100 historical-odds prematch evidence gap queue.

Consumes the row-level historical odds audit and its acquisition manifest;
it NEVER promotes archived price completeness or claimed timestamps to
independently authenticated pre-kickoff bookmaker prices.

Run after scripts/audit_historical_odds.py. Output is a research remediation
queue, NOT an authorization to replay as timestamped opening/closing prices.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def _count(value):
    return type(value) is int and value >= 0


def summarize(audit, manifest):
    base = {
        "status": "INVALID_AUDIT_INPUT",
        "production_ready": False,
        "historical_prematch_odds_authenticated": False,
        "historical_quote_eligibility_count": 0,
        "issues": [],
        "cohorts": [],
    }
    if not isinstance(audit, dict) or not isinstance(manifest, dict):
        base["issues"].append("missing_audit_or_manifest")
        return base
    time = audit.get("timestamp_audit")
    sources = manifest.get("sources_imported")
    if not isinstance(time, dict) or not isinstance(sources, list):
        base["issues"].append("missing_timestamp_audit_or_sources")
        return base
    cohorts = time.get("by_season_league")
    if not isinstance(cohorts, dict) or not cohorts:
        base["issues"].append("missing_cohort_chronology")
        return base
    records = audit.get("records")
    if not _count(records) or records == 0 or records != manifest.get("records_imported"):
        base["issues"].append("odds_manifest_total_mismatch")
    missing_source_keys = set(cohorts)
    all_quote = all_kickoff = all_declared = all_missing_quote = all_missing_kickoff = 0
    total = 0
    seen = set()

    for source in sources:
        if not isinstance(source, dict):
            base["issues"].append("invalid_source_entry")
            continue
        season, league = source.get("season"), source.get("league")
        if not isinstance(season, str) or not isinstance(league, str):
            base["issues"].append("invalid_source_cohort_key")
            continue
        key = season + "|" + league
        if key in seen:
            base["issues"].append("duplicate_source_cohort:" + key)
            continue
        seen.add(key)
        item = cohorts.get(key)
        if not isinstance(item, dict):
            base["issues"].append("source_cohort_missing_chronology:" + key)
            continue
        missing_source_keys.discard(key)
        fields = ("records", "quote_timestamp_present", "kickoff_timestamp_present",
                  "missing_quote_timestamp", "missing_kickoff_timestamp",
                  "both_timestamp_fields_present", "declared_quote_before_kickoff",
                  "quote_after_kickoff", "quote_at_kickoff", "invalid_time_fields",
                  "conflicting_aliases", "externally_authenticated_prematch_rows")
        if any(not _count(item.get(f)) for f in fields):
            base["issues"].append("invalid_cohort_counts:" + key)
            continue
        n = item["records"]
        if (n != source.get("odds_rows_imported")
                or item["quote_timestamp_present"] > n
                or item["kickoff_timestamp_present"] > n
                or item["both_timestamp_fields_present"] > min(
                    item["quote_timestamp_present"], item["kickoff_timestamp_present"])
                or item["missing_quote_timestamp"] > n
                or item["missing_kickoff_timestamp"] > n
                or item["declared_quote_before_kickoff"] > item["both_timestamp_fields_present"]
                or item["externally_authenticated_prematch_rows"] != 0
                or item.get("historical_source_timestamp_authenticated") is not False):
            base["issues"].append("inconsistent_or_unauthenticated_cohort:" + key)
            continue
        all_quote += item["quote_timestamp_present"]
        all_kickoff += item["kickoff_timestamp_present"]
        all_declared += item["declared_quote_before_kickoff"]
        all_missing_quote += item["missing_quote_timestamp"]
        all_missing_kickoff += item["missing_kickoff_timestamp"]
        total += n
        base["cohorts"].append({
            "season": season,
            "league": league,
            "records": n,
            "quote_timestamp_present": item["quote_timestamp_present"],
            "kickoff_timestamp_present": item["kickoff_timestamp_present"],
            "missing_quote_timestamp": item["missing_quote_timestamp"],
            "missing_kickoff_timestamp": item["missing_kickoff_timestamp"],
            "declared_before_kickoff_unattested": item["declared_quote_before_kickoff"],
            "historically_authenticated_prematch_rows": 0,
            "declared_csv_source_url": source.get("url"),
            "requires": [
                "independently_timestamped_historical_quote_or_capture_evidence",
                "source_identity_and_fixture_binding",
                "kickoff_timestamp_with_timezone",
                "raw_quote_bytes_and_retrieval_chronology",
            ],
        })
    if missing_source_keys:
        base["issues"].append("unmatched_audit_cohorts:" + ",".join(sorted(missing_source_keys)))
    if (total != records
            or all_quote != time.get("rows_with_quote_timestamp")
            or all_kickoff != time.get("rows_with_kickoff_timestamp")
            or all_declared != time.get("declared_quote_before_kickoff_rows")
            or all_missing_quote != time.get("missing_quote_timestamp_rows")
            or all_missing_kickoff != time.get("missing_kickoff_timestamp_rows")):
        base["issues"].append("cohort_totals_do_not_reconcile")
    if (time.get("historical_source_timestamp_authenticated") is not False
            or time.get("externally_authenticated_prematch_rows") != 0
            or time.get("prematch_evidence_gate") !=
            "BLOCKED_UNAUTHENTICATED_HISTORICAL_TIMESTAMPS"):
        base["issues"].append("unsupported_historical_authentication_claim")
    if audit.get("blockers"):
        base["issues"].append("underlying_odds_structural_audit_blocked")
    if base["issues"]:
        base["cohorts"] = []
        return base
    base.update(
        status="HISTORICAL_PREMATCH_EVIDENCE_MISSING",
        records_checked=records,
        quote_timestamp_present=all_quote,
        kickoff_timestamp_present=all_kickoff,
        missing_quote_timestamp=all_missing_quote,
        missing_kickoff_timestamp=all_missing_kickoff,
        declared_before_kickoff_unattested=all_declared,
        cohorts=sorted(base["cohorts"],
                       key=lambda x: (-x["missing_quote_timestamp"],
                                      -x["missing_kickoff_timestamp"],
                                      x["season"], x["league"])),
        interpretation="Historical odds availability is not authenticated. These cohorts are collection priorities, never valid prematch trading observations or ROI/CLV proof.",
    )
    return base


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, default=Path("data/matches/historical_odds_quality_audit.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/matches/historical_odds_manifest.json"))
    parser.add_argument("--output", type=Path, default=Path("data/matches/m100_historical_odds_evidence_gaps.json"))
    args = parser.parse_args()
    report = summarize(json.loads(args.audit.read_text(encoding="utf-8")),
                       json.loads(args.manifest.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report.get(k) for k in
                      ("status", "records_checked", "quote_timestamp_present",
                       "kickoff_timestamp_present", "missing_quote_timestamp",
                       "missing_kickoff_timestamp", "historical_quote_eligibility_count",
                       "issues")}, ensure_ascii=False))
    # Invalid audits must fail CI. A correctly BLOCKED production gate is an
    # expected research result, not a CI failure.
    return 1 if report["status"] == "INVALID_AUDIT_INPUT" else 0


if __name__ == "__main__":
    raise SystemExit(main())
