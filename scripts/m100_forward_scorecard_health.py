"""M100 forward-scorecard completeness, source-gap and denominator audit.

Only the earliest registered freeze of a unique fixture can count.
A lagging published review, missing outcome, invalid score, source conflict or
missing earliest-run artifact prevents ANY complete-cohort accuracy claim.
This checks existing declared research reports against the run registry; it
does not reauthenticate ESPN publisher clocks, recalculate forecasts, or
create an untouched independent holdout.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.m100_unique_forward_cohort import _registry_runs

LEAGUES = {
    "eng.1": "English Premier League",
    "esp.1": "Spain La Liga",
    "ger.1": "Germany Bundesliga",
    "ita.1": "Italy Serie A",
    "fra.1": "France Ligue 1",
    "ned.1": "Netherlands Eredivisie",
    "aus.1": "Australia A-League",
}
MID = re.compile(r"espn:([a-z]+\.[0-9]+):[0-9]+\Z")
HEX = re.compile(r"[a-f0-9]{64}\Z")
SCORED = "RESEARCH_SCORE_RECALCULATED"
UNRESOLVED = "UNRESOLVED_PRIMARY_FREEZE"


def _reason(value):
    if value is None:
        return "missing_reason"
    if not isinstance(value, str) or not value or len(value) > 250:
        raise ValueError("invalid_case_reason")
    if value == "AWAITING_POSSIBLE_FULL_TIME":
        return "awaiting_full_time"
    if value == "POSTMATCH_EVIDENCE_PENDING":
        return "postmatch_source_pending"
    if value == "earliest_run_artifact_or_review_missing":
        return "earliest_run_artifact_missing"
    if value == "earliest_run_outside_selected_window":
        return "earliest_run_not_selected"
    if value.startswith("invalid_frozen_three_way_probabilities"):
        return "invalid_frozen_probabilities"
    if value in ("OUTCOME_OR_FROZEN_EVIDENCE_BLOCKED", "NOT_SCORED"):
        return "invalid_or_unscored_evidence"
    if value == "unverified_primary":
        return "earliest_run_unverified"
    return "other_blocker"


def audit(registry, summary):
    """Check a published postmatch summary, never substitute later model runs."""
    runs = _registry_runs(registry)
    if (not isinstance(summary, dict)
            or summary.get("status") != "REAL_90MIN_RESEARCH_OUTCOMES_NOT_PRODUCTION"
            or summary.get("production_ready") is not False
            or summary.get("source_identity_authenticated") is not False
            or summary.get("source_clocks_authenticated") is not False
            or summary.get("untouched_out_of_sample_verified") is not False
            or summary.get("official_m100_release_gate_modified") is not False
            or not isinstance(summary.get("reports"), list)
            or not isinstance(summary.get("missing_artifact_or_review_runs"), list)):
        raise ValueError("invalid_nonproduction_postmatch_summary")
    diag = summary.get("distinct_fixture_research_diagnostic")
    if (not isinstance(diag, dict)
            or diag.get("status") != "UNAUTHENTICATED_DISTINCT_FIXTURE_RESEARCH_DIAGNOSTIC"
            or diag.get("production_ready") is not False
            or diag.get("source_clock_authenticated") is not False
            or diag.get("source_publisher_authenticated") is not False
            or diag.get("out_of_sample_independence_verified") is not False
            or diag.get("official_release_gate_matches_scored") != 0
            or diag.get("official_M100_accuracy_changed") is not False
            or not isinstance(diag.get("unique_cases"), list)):
        raise ValueError("invalid_nonproduction_distinct_cohort_report")
    # Prefer the explicit selected run set on new reports. Old committed
    # summaries can be read only when every selected run has its own report.
    documented = summary.get("selected_run_ids")
    reports = {}
    for doc in summary["reports"]:
        if not isinstance(doc, dict):
            raise ValueError("malformed_postmatch_run_summary")
        rid = str(doc.get("forward_run_id"))
        if rid in reports or rid not in runs:
            raise ValueError("duplicate_or_unknown_postmatch_run")
        if (doc.get("frozen_index_sha256") != runs[rid]["sha"]
                or type(doc.get("total_frozen")) is not int
                or doc["total_frozen"] != len(runs[rid]["ids"])
                or type(doc.get("research_scored")) is not int
                or type(doc.get("unresolved_frozen")) is not int
                or doc["research_scored"] < 0 or doc["unresolved_frozen"] < 0
                or doc["research_scored"] + doc["unresolved_frozen"]
                   != doc["total_frozen"]
                or doc.get("all_frozen_matches_scored")
                   is not (doc["unresolved_frozen"] == 0 and
                           doc["total_frozen"] > 0)):
            raise ValueError("postmatch_run_counts_or_index_hash_disagree")
        reports[rid] = doc
    if documented is None:
        if diag.get("selected_run_count") != len(reports):
            raise ValueError("legacy_summary_cannot_recover_missing_selected_runs")
        selected = sorted(reports)
        selection_schema = "LEGACY_ALL_REPORTS_PRESENT"
    else:
        if (not isinstance(documented, list)
                or any(not isinstance(r, str) or r not in runs for r in documented)
                or len(set(documented)) != len(documented)):
            raise ValueError("unknown_or_duplicate_selected_runs")
        selected = documented
        selection_schema = "EXPLICIT_SELECTED_RUN_IDS"
    if (diag.get("research_registry_runs") > len(runs)
            or diag.get("selected_run_count") != len(selected)
            or diag.get("reported_run_count") != len(reports)
            or any(r not in selected for r in reports)):
        raise ValueError("inconsistent_selected_run_counts")
    selected_cases = {mid for rid in selected for mid in runs[rid]["ids"]}
    raw_cases = diag["unique_cases"]
    if (len(raw_cases) != len(selected_cases)
            or diag.get("distinct_frozen_fixtures") != len(selected_cases)):
        raise ValueError("distinct_fixture_denominator_mismatch")
    ownership = {}
    for rid, item in sorted(runs.items(), key=lambda p: (p[1]["when"], int(p[0]))):
        for mid in item["ids"]:
            ownership.setdefault(mid, rid)
    seen = set()
    scored = 0
    by_league = defaultdict(lambda: {"distinct_fixtures": 0,
                                     "research_scored": 0,
                                     "unresolved": 0,
                                     "unresolved_reasons": Counter()})
    all_reasons = Counter()
    per_run = Counter()
    for sample in raw_cases:
        if not isinstance(sample, dict):
            raise ValueError("malformed_unique_case")
        mid = sample.get("match_id")
        if (not isinstance(mid, str) or MID.fullmatch(mid) is None
                or mid not in selected_cases or mid in seen):
            raise ValueError("unknown_or_duplicate_distinct_fixture")
        seen.add(mid)
        first = ownership[mid]
        if sample.get("earliest_declared_freeze_run") != first:
            raise ValueError("latest_freeze_replaced_original_forecast")
        league = MID.fullmatch(mid).group(1)
        league_counts = by_league[league]
        league_counts["distinct_fixtures"] += 1
        per_run[first] += 1
        if sample.get("status") == SCORED:
            if (sample.get("reason") is not None
                    or sample.get("contributed_to_research_metrics") is not True
                    or first not in reports):
                raise ValueError("forged_or_unbound_scored_case")
            scored += 1
            league_counts["research_scored"] += 1
        elif sample.get("status") == UNRESOLVED:
            if sample.get("contributed_to_research_metrics") is not False:
                raise ValueError("unresolved_case_counted_in_accuracy")
            reason = sample.get("reason")
            if first not in selected:
                if reason != "earliest_run_outside_selected_window":
                    raise ValueError("earliest_unselected_run_reason_disagrees")
            elif first not in reports:
                if reason != "earliest_run_artifact_or_review_missing":
                    raise ValueError("earliest_missing_report_reason_disagrees")
            category = _reason(reason)
            all_reasons[category] += 1
            league_counts["unresolved"] += 1
            league_counts["unresolved_reasons"][category] += 1
        else:
            raise ValueError("unknown_unique_fixture_status")
    if (seen != selected_cases
            or diag.get("internally_consistent_native_source_research_scores") != scored
            or diag.get("unresolved_distinct_fixtures") != len(selected_cases) - scored
            or diag.get("redundant_run_fixture_occurrences_excluded") !=
                sum(len(runs[r]["ids"]) for r in selected) - len(selected_cases)):
        raise ValueError("inconsistent_reported_unique_case_counts")
    complete = bool(selected_cases) and scored == len(selected_cases)
    if (diag.get("all_distinct_fixtures_verified") is not complete
            or (diag.get("descriptive_accuracy_only_if_all_distinct_complete") is not None)
               != complete):
        raise ValueError("incomplete_cases_promoted_to_accuracy")
    if complete:
        # The compact summary does not retain per-match actuals and frozen
        # probabilities. Shape validation CANNOT independently authenticate
        # or recompute the descriptive accuracy. This is always reported.
        metric = diag["descriptive_accuracy_only_if_all_distinct_complete"]
        if (not isinstance(metric, dict)
                or metric.get("unique_fixtures") != scored
                or type(metric.get("top_choice_accuracy")) not in (int, float)
                or not 0 <= metric["top_choice_accuracy"] <= 1
                or metric.get("independent_untouched_holdout_verified") is not False):
            raise ValueError("invalid_complete_research_metric_shape")
    pending_runs = sorted(set(runs) - set(selected), key=int)
    unreported_selected = sorted(set(selected) - set(reports), key=int)
    all_registry_fixtures = {mid for row in runs.values() for mid in row["ids"]}
    unselected_fixtures = all_registry_fixtures - selected_cases
    # A later run containing ONLY fixtures first frozen in a selected primary
    # run is an intentional redundant download omission, not an OOS gap.
    # Missing earliest-owner runs, however, must still block completeness.
    omitted_primary = sorted(
        (rid for rid in pending_runs if any(ownership[mid] == rid for mid in runs[rid]["ids"])),
        key=int)
    omitted_duplicate_only = sorted(set(pending_runs) - set(omitted_primary), key=int)
    all_owner_runs_reviewed = not omitted_primary and not unreported_selected
    league_summary = {
        league: {
            "league_name": LEAGUES.get(league, "Other"),
            "distinct_fixtures": item["distinct_fixtures"],
            "research_scored": item["research_scored"],
            "unresolved": item["unresolved"],
            "unresolved_reasons": dict(sorted(item["unresolved_reasons"].items())),
            "accuracy": None,
        }
        for league, item in sorted(by_league.items())
    }
    if sum(row["distinct_fixtures"] for row in league_summary.values()) != len(selected_cases):
        raise ValueError("league_denominator_disagrees")
    return {
        "status": ("COMPLETE_DECLARED_RESEARCH_ONLY_UNAUTHENTICATED"
                   if complete and all_owner_runs_reviewed else
                   "INCOMPLETE_PROSPECTIVE_COHORT_NO_ACCURACY"),
        "registry_runs_checked": len(runs),
        "review_selected_run_count": len(selected),
        "review_reports_available": len(reports),
        "review_selected_runs_missing_reports": unreported_selected,
        "registry_runs_not_in_review": pending_runs,
        "unreviewed_earliest_owner_runs": omitted_primary,
        "omitted_duplicate_only_later_runs": omitted_duplicate_only,
        "all_registry_earliest_owner_runs_reviewed": all_owner_runs_reviewed,
        "selected_run_identity_basis": selection_schema,
        "all_registry_distinct_fixtures": len(all_registry_fixtures),
        "selected_distinct_fixtures": len(selected_cases),
        "registered_fixtures_absent_from_review_selection": len(unselected_fixtures),
        "research_scored_distinct_fixtures": scored,
        "unresolved_selected_distinct_fixtures": len(selected_cases) - scored,
        "incomplete_reasons": dict(sorted(all_reasons.items())),
        "by_league": league_summary,
        "all_selected_fixtures_scored": complete,
        "full_registry_coverage_verified": not pending_runs,
        "full_distinct_fixture_owner_coverage_verified": all_owner_runs_reviewed,
        "overall_accuracy_authorized": False,
        "accuracy_recomputed_from_raw_outcomes": False,
        "frozen_probabilities_rechecked_from_original_bytes": False,
        "official_m100_accuracy_changed": False,
        "untouched_out_of_sample_verified": False,
        "publisher_and_source_time_authenticated": False,
        "production_ready": False,
        "interpretation": (
            "Research-only completeness audit. Counts refer to DISTINCT earliest "
            "registered frozen fixtures, not each run occurrence. A missing "
            "earliest artifact, unverified score or unreviewed registry run is "
            "not a loss or a win. Incomplete cohorts have NO accuracy rate; "
            "even complete summaries require independent source authentication "
            "and original frozen probabilities before official accuracy claims."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("refusing to overwrite research scorecard health output", file=sys.stderr)
        return 2
    try:
        reg_bytes, summary_bytes = args.registry.read_bytes(), args.summary.read_bytes()
        report = audit(json.loads(reg_bytes), json.loads(summary_bytes))
        report["registry_file_sha256"] = hashlib.sha256(reg_bytes).hexdigest()
        report["summary_file_sha256"] = hashlib.sha256(summary_bytes).hexdigest()
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({k: report[k] for k in (
            "status", "all_registry_distinct_fixtures",
            "selected_distinct_fixtures", "research_scored_distinct_fixtures",
            "unresolved_selected_distinct_fixtures", "incomplete_reasons",
            "registry_runs_not_in_review", "overall_accuracy_authorized"
        )}, ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        print("FORWARD_SCORECARD_AUDIT_BLOCKED: " + str(exc)[:250], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
