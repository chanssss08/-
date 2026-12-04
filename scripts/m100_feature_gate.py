"""Fail-closed M100 historical feature coverage and provenance-declaration gate.

The source audit is offline. Archived data completeness is distinct from verified
pre-kickoff availability. Neither one authenticates a provider or capture clock.
Usage: python -m scripts.m100_feature_gate [feature-availability-audit.json]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

FEATURES = ("xg", "1x2_odds", "asian_handicap_odds", "over_under_odds", "injuries")


def _count(value):
    return type(value) is int and value >= 0


def assess(report):
    issues = []
    features = {}
    if not isinstance(report, dict):
        return {"status": "BLOCKED", "production_ready": False,
                "issues": ["invalid_report"], "features": {}}

    archive = report.get("archived_feature_groups")
    prematch = report.get("pre_match_feature_groups")
    if not isinstance(archive, dict) or not isinstance(prematch, dict):
        return {"status": "BLOCKED", "production_ready": False,
                "issues": ["missing_feature_groups"], "features": {}}

    results = report.get("records_checked")
    if not _count(results) or results == 0:
        issues.append("invalid_result_row_count")

    for key in FEATURES:
        a, p = archive.get(key), prematch.get(key)
        if not isinstance(a, dict) or not isinstance(p, dict):
            issues.append(f"{key}:missing_audit")
            features[key] = {"archive_complete": None, "prematch_verified": False}
            continue
        n, complete = a.get("records_checked"), a.get("complete_rows")
        if not _count(n) or n == 0 or not _count(complete) or complete > n:
            issues.append(f"{key}:invalid_archive_counts")
        declared_coverage = a.get("coverage")
        if (_count(n) and n > 0 and _count(complete) and complete <= n
                and (type(declared_coverage) not in (int, float)
                     or abs(declared_coverage - complete / n) > 0.00001)):
            issues.append(f"{key}:archive_coverage_mismatch")

        flag = p.get("pre_kickoff_availability_verified")
        if type(flag) is not bool:
            issues.append(f"{key}:invalid_prematch_flag")
        verified = flag is True
        if not verified:
            issues.append(f"{key}:prematch_unverified")
        if key == "xg" and p.get("status") == "POST_MATCH_MEASUREMENT_ONLY" and verified:
            issues.append("xg:postmatch_data_cannot_be_prematch_verified")
        if verified and p.get("status") in ("NOT_VERIFIED_FOR_PREMATCH", "NOT_AVAILABLE"):
            issues.append(f"{key}:contradictory_prematch_status")
        features[key] = {
            "archive_checked": n, "archive_complete": complete,
            "archive_coverage": round(complete / n, 6) if _count(n) and n and _count(complete) and complete <= n else None,
            "prematch_verified": verified,
            "prematch_status": p.get("status"),
        }

    # xG archive rows can exceed result rows. Exact matched fixtures use the
    # result-row denominator, NOT the archive-row denominator.
    xg = archive.get("xg", {})
    if isinstance(xg, dict):
        exact = xg.get("exact_fixture_key_matches")
        if (not _count(exact) or not _count(results)
                or exact > results):
            issues.append("xg:invalid_exact_match_count")
        else:
            features["xg"]["exact_result_matches"] = exact
            features["xg"]["exact_result_coverage"] = round(exact / results, 6) if results else None
            declared = xg.get("matched_result_coverage")
            if type(declared) not in (int, float) or abs(declared - exact / results) > 0.00001:
                issues.append("xg:matched_result_coverage_mismatch")
        leagues = xg.get("coverage_by_league")
        if not isinstance(leagues, dict) or not leagues:
            issues.append("xg:missing_league_breakdown")
        else:
            by_league = {}
            for league, row in sorted(leagues.items()):
                if not isinstance(row, dict):
                    issues.append("xg:invalid_league_breakdown")
                    continue
                nr, nx = row.get("results"), row.get("exact_matches")
                if not _count(nr) or not _count(nx) or nx > nr:
                    issues.append(f"xg:{league}:invalid_match_counts")
                    continue
                cov = round(nx / nr, 6) if nr else None
                if nr == 0 or type(row.get("coverage")) not in (int, float) or abs(row["coverage"] - cov) > 0.00001:
                    issues.append(f"xg:{league}:coverage_mismatch")
                by_league[league] = {"result_rows": nr, "matched_rows": nx, "coverage": cov}
            features["xg"]["by_league"] = by_league
            if (_count(results) and sum(r["result_rows"] for r in by_league.values()) != results
                    or _count(exact) and sum(r["matched_rows"] for r in by_league.values()) != exact):
                issues.append("xg:league_totals_mismatch")

    if report.get("historical_pre_kickoff_availability_verified") is not True:
        issues.append("historical_prematch_gate_closed")
    return {
        "status": "BLOCKED" if issues else "DECLARED_COVERAGE_CHECKED",
        "production_ready": False,
        "issues": sorted(set(issues)),
        "features": features,
        "warning": "Archived features and source declarations are not independent proof of historical prematch availability or provenance.",
    }


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "data/matches/feature_availability_audit.json")
    result = assess(json.loads(path.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if not result["issues"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
