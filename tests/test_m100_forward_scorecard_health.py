"""M100 prospective scorecard coverage cannot select easy wins or late freezes."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.m100_forward_scorecard_health import audit, main
from scripts.m100_unique_forward_cohort import evaluate_unique_forward_cohort
from test_m100_unique_forward_cohort import (
    RID1, RID2, FIRST, SECOND, reg, done, pending, outcome_run,
)

ROOT = Path(__file__).resolve().parents[1]


def summary(*, registry=None, rows_first=None, rows_second=None,
            include_first=True, explicit=True, selected=None):
    registry = registry if registry is not None else reg()
    selected = selected if selected is not None else [RID1, RID2]
    reports_by_run = {}
    if include_first:
        reports_by_run[RID1] = outcome_run(RID1, rows_first)
    if RID2 in selected:
        reports_by_run[RID2] = outcome_run(RID2, rows_second)
    dedup = evaluate_unique_forward_cohort(registry, reports_by_run,
                                          selected_run_ids=selected)
    brief = [{
        "forward_run_id": rid, "total_frozen": doc["total_frozen"],
        "research_scored": sum(x["status"] ==
            "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY" for x in doc["fixtures"]),
        "unresolved_frozen": sum(x["status"] !=
            "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY" for x in doc["fixtures"]),
        "all_frozen_matches_scored": all(x["status"] ==
            "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY" for x in doc["fixtures"]),
        "frozen_index_sha256": doc["frozen_index_sha256"],
    } for rid, doc in reports_by_run.items()]
    doc = {
        "status": "REAL_90MIN_RESEARCH_OUTCOMES_NOT_PRODUCTION",
        "reports": brief,
        "missing_artifact_or_review_runs": [],
        "distinct_fixture_research_diagnostic": dedup,
        "source_identity_authenticated": False,
        "source_clocks_authenticated": False,
        "untouched_out_of_sample_verified": False,
        "production_ready": False,
        "official_m100_release_gate_modified": False,
    }
    if explicit:
        doc["selected_run_ids"] = selected
    return doc


class ForwardScorecardCompletenessTests(unittest.TestCase):
    def test_complete_declared_research_remains_unverified_and_not_official(self):
        x = audit(reg(), summary())
        self.assertEqual(x["selected_distinct_fixtures"], 2)
        self.assertEqual(x["research_scored_distinct_fixtures"], 2)
        self.assertEqual(x["status"],
                         "COMPLETE_DECLARED_RESEARCH_ONLY_UNAUTHENTICATED")
        self.assertFalse(x["overall_accuracy_authorized"])
        self.assertFalse(x["accuracy_recomputed_from_raw_outcomes"])
        self.assertFalse(x["production_ready"])

    def test_pending_original_is_not_replaced_by_later_winning_freeze(self):
        s = summary(rows_first=[pending(FIRST), done(SECOND)])
        result = audit(reg(), s)
        self.assertEqual(result["research_scored_distinct_fixtures"], 1)
        self.assertEqual(result["unresolved_selected_distinct_fixtures"], 1)
        self.assertEqual(result["incomplete_reasons"], {"postmatch_source_pending": 1})
        self.assertEqual(result["status"], "INCOMPLETE_PROSPECTIVE_COHORT_NO_ACCURACY")
        self.assertIsNone(result["by_league"]["eng.1"]["accuracy"])

    def test_missing_earliest_artifact_is_not_repaired_by_latest_report(self):
        s = summary(include_first=False)
        result = audit(reg(), s)
        self.assertEqual(result["research_scored_distinct_fixtures"], 0)
        self.assertEqual(result["unresolved_selected_distinct_fixtures"], 2)
        self.assertIn(RID1, result["review_selected_runs_missing_reports"])
        self.assertEqual(result["incomplete_reasons"],
                         {"earliest_run_artifact_missing": 2})

    def test_extra_registry_run_is_visible_and_disables_complete_cohort_label(self):
        registry = reg()
        registry["runs"].append({
            "run_id": "49999999999", "index_sha256": "c" * 64,
            "analysis_run_started_at_utc": "2026-10-24T00:00:00Z",
            "frozen_match_ids": ["espn:eng.1:499999999"],
            "frozen_match_count": 1, "production_ready": False,
        })
        result = audit(registry, summary(registry=registry))
        self.assertEqual(result["selected_distinct_fixtures"], 2)
        self.assertEqual(result["all_registry_distinct_fixtures"], 3)
        self.assertEqual(result["registered_fixtures_absent_from_review_selection"], 1)
        self.assertIn("49999999999", result["registry_runs_not_in_review"])
        self.assertEqual(result["status"], "INCOMPLETE_PROSPECTIVE_COHORT_NO_ACCURACY")

    def test_report_cannot_promote_partial_cohort_metrics(self):
        s = summary(rows_first=[pending(FIRST), done(SECOND)])
        s["distinct_fixture_research_diagnostic"][
            "descriptive_accuracy_only_if_all_distinct_complete"] = {
                "unique_fixtures": 1, "top_choice_accuracy": 1.0
            }
        with self.assertRaisesRegex(ValueError, "incomplete_cases_promoted"):
            audit(reg(), s)

    def test_later_run_cannot_replace_owner_by_forging_earliest_id(self):
        s = summary()
        s["distinct_fixture_research_diagnostic"]["unique_cases"][0][
            "earliest_declared_freeze_run"] = RID2
        with self.assertRaisesRegex(ValueError, "latest_freeze_replaced"):
            audit(reg(), s)

    def test_duplicate_or_unknown_case_cannot_change_denominator(self):
        s = summary()
        s["distinct_fixture_research_diagnostic"]["unique_cases"][1][
            "match_id"] = FIRST
        with self.assertRaisesRegex(ValueError, "unknown_or_duplicate"):
            audit(reg(), s)

    def test_mismatched_frozen_artifact_index_hash_blocks(self):
        s = summary()
        s["reports"][0]["frozen_index_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "postmatch_run_counts_or_index_hash"):
            audit(reg(), s)

    def test_scored_case_without_earliest_report_is_forgery(self):
        s = summary(include_first=False)
        s["distinct_fixture_research_diagnostic"]["unique_cases"][0].update(
            status="RESEARCH_SCORE_RECALCULATED", reason=None,
            contributed_to_research_metrics=True)
        with self.assertRaisesRegex(ValueError, "forged_or_unbound_scored_case"):
            audit(reg(), s)

    def test_legacy_selection_accepts_only_all_reported(self):
        self.assertEqual(
            audit(reg(), summary(explicit=False))["selected_run_identity_basis"],
            "LEGACY_ALL_REPORTS_PRESENT")
        incomplete = summary(include_first=False, explicit=False)
        with self.assertRaisesRegex(ValueError, "legacy_summary_cannot_recover"):
            audit(reg(), incomplete)

    def test_current_committed_repository_summary_has_no_fabricated_accuracy(self):
        r = json.loads((ROOT / "data/matches/m100_forward_freeze_registry.json").read_text())
        d = json.loads((ROOT / "data/matches/m100_real_postmatch_latest.json").read_text())
        result = audit(r, d)
        self.assertGreater(result["selected_distinct_fixtures"], 0)
        self.assertFalse(result["overall_accuracy_authorized"])
        self.assertFalse(result["production_ready"])
        if result["unresolved_selected_distinct_fixtures"]:
            self.assertEqual(result["status"],
                             "INCOMPLETE_PROSPECTIVE_COHORT_NO_ACCURACY")
            self.assertTrue(all(x["accuracy"] is None
                                for x in result["by_league"].values()))

    def test_cli_generates_report_once_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            paths = [p / x for x in ("reg.json", "summary.json", "audit.json")]
            paths[0].write_text(json.dumps(reg()), encoding="utf-8")
            paths[1].write_text(json.dumps(summary()), encoding="utf-8")
            cmd = ["--registry", str(paths[0]), "--summary", str(paths[1]),
                   "--output", str(paths[2])]
            self.assertEqual(main(cmd), 0)
            original = paths[2].read_bytes()
            self.assertEqual(main(cmd), 2)
            self.assertEqual(paths[2].read_bytes(), original)
            doc = json.loads(original)
            self.assertEqual(len(doc["registry_file_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
