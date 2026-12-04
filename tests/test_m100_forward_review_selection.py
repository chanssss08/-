"""Earliest forward forecast owners remain reviewable beyond seven days."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from scripts.m100_forward_review_selection import select, main
from scripts.m100_forward_scorecard_health import audit as audit_scorecard
from test_m100_forward_scorecard_health import summary as scorecard_summary
from test_m100_unique_forward_cohort import RID1, RID2, reg

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-11-15T12:00:00Z"


def add_owner(registry, run_id, match_id, when):
    registry["runs"].append({
        "run_id": run_id, "index_sha256": "c" * 64,
        "analysis_run_started_at_utc": when,
        "frozen_match_ids": [match_id], "frozen_match_count": 1,
        "production_ready": False,
    })


class PrimaryForwardSelectionTests(unittest.TestCase):
    def test_older_than_seven_days_is_still_selected(self):
        result = select(reg(), now_utc=NOW)
        self.assertEqual(result["selected_primary_run_ids"], [RID1])
        self.assertEqual(result["duplicate_only_later_runs_not_fetched"], 1)
        self.assertEqual(result["selected_distinct_fixtures"], 2)
        self.assertFalse(result["research_accuracy_authorized"])

    def test_earliest_owner_not_replaced_by_later_winning_research_freeze(self):
        result = select(reg(reverse=True), now_utc=NOW)
        self.assertEqual(result["selected_primary_run_ids"], [RID1])
        self.assertNotIn(RID2, result["selected_primary_run_ids"])

    def test_new_unique_fixture_owner_is_selected_while_redundant_copy_ignored(self):
        data = reg()
        add_owner(data, "49999999999", "espn:fra.1:12345", "2026-11-10T11:00:00Z")
        selected = select(data, now_utc=NOW)
        self.assertEqual(selected["selected_primary_run_ids"], [RID1, "49999999999"])
        self.assertEqual(selected["registered_distinct_fixtures"], 3)
        self.assertEqual(selected["unselected_distinct_fixtures"], 0)

    def test_older_than_ninety_day_artifact_is_flagged_not_replaced(self):
        result = select(reg(), now_utc="2027-03-15T12:00:00Z")
        self.assertEqual(result["selected_primary_runs_older_than_artifact_retention"], [RID1])
        self.assertEqual(result["selected_primary_run_ids"], [RID1])

    def test_run_cap_reports_explicit_unreviewed_unique_fixtures(self):
        data = reg()
        for i in range(25):
            add_owner(data, str(50000000000 + i),
                      "espn:fra.1:" + str(9000 + i),
                      "2026-11-01T10:00:00Z")
        result = select(data, now_utc=NOW)
        self.assertEqual(result["status"], "PRIMARY_FREEZE_REVIEW_CAPACITY_EXCEEDED")
        self.assertEqual(len(result["selected_primary_run_ids"]), 25)
        self.assertEqual(len(result["unselected_primary_run_ids"]), 1)
        self.assertEqual(result["unselected_distinct_fixtures"], 1)
        self.assertFalse(result["production_ready"])

    def test_future_declared_freeze_is_rejected(self):
        data = reg()
        add_owner(data, "49999999999", "espn:fra.1:12345", "2027-11-10T00:00:00Z")
        with self.assertRaisesRegex(ValueError, "declared_in_the_future"):
            select(data, now_utc=NOW)

    def test_invalid_time_and_capacity_are_rejected(self):
        for now in ("not-time", "2026-10-30T00:00:00", None):
            with self.subTest(now=now):
                with self.assertRaises(ValueError):
                    select(reg(), now_utc=now)
        for limit in (0, 26, True, -1, 1.5):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "clock_or_capacity"):
                    select(reg(), now_utc=NOW, max_runs=limit)

    def test_duplicate_only_run_does_not_block_full_distinct_cohort_health(self):
        result = audit_scorecard(reg(), scorecard_summary(
            selected=[RID1], explicit=True))
        self.assertEqual(result["selected_distinct_fixtures"], 2)
        self.assertTrue(result["all_registry_earliest_owner_runs_reviewed"])
        self.assertEqual(result["omitted_duplicate_only_later_runs"], [RID2])
        self.assertEqual(result["unreviewed_earliest_owner_runs"], [])
        self.assertFalse(result["full_registry_coverage_verified"])
        self.assertTrue(result["full_distinct_fixture_owner_coverage_verified"])
        self.assertEqual(result["status"],
                         "COMPLETE_DECLARED_RESEARCH_ONLY_UNAUTHENTICATED")
        self.assertFalse(result["overall_accuracy_authorized"])

    def test_missing_new_earliest_owner_is_true_incomplete_cohort(self):
        data = reg()
        add_owner(data, "49999999999", "espn:fra.1:12345", "2026-11-10T11:00:00Z")
        result = audit_scorecard(data, scorecard_summary(
            registry=data, selected=[RID1], explicit=True))
        self.assertEqual(result["unreviewed_earliest_owner_runs"], ["49999999999"])
        self.assertEqual(result["registered_fixtures_absent_from_review_selection"], 1)
        self.assertEqual(result["status"], "INCOMPLETE_PROSPECTIVE_COHORT_NO_ACCURACY")
        self.assertFalse(result["overall_accuracy_authorized"])

    def test_live_committed_registry_picks_primary_runs_without_duplication(self):
        registry = json.loads((ROOT/"data/matches/m100_forward_freeze_registry.json").read_text())
        selected = select(registry, now_utc="2026-11-15T12:00:00Z")
        self.assertGreater(selected["registered_distinct_fixtures"], 0)
        self.assertLessEqual(len(selected["selected_primary_run_ids"]), 25)
        self.assertEqual(selected["unselected_distinct_fixtures"], 0)
        self.assertGreaterEqual(selected["duplicate_only_later_runs_not_fetched"], 1)

    def test_cli_writes_original_owner_ids_and_blocks_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            regfile, outfile, auditfile = [p/x for x in (
                "registry.json", "run_ids.txt", "review_audit.json")]
            # Use current-era time for the synthetic 2026 freeze.
            regfile.write_text(json.dumps(reg()), encoding="utf-8")
            argv = ["--registry", str(regfile),
                    "--run-ids-output", str(outfile),
                    "--audit-output", str(auditfile)]
            self.assertEqual(main(argv), 0)
            self.assertEqual(outfile.read_text().splitlines(), [RID1])
            previous = auditfile.read_bytes()
            self.assertEqual(main(argv), 2)
            self.assertEqual(auditfile.read_bytes(), previous)

    def test_workflow_runs_primary_selector_and_does_not_publish_if_it_fails(self):
        flow = (ROOT/".github/workflows/m100-forward-postmatch.yml").read_text()
        self.assertIn("python scripts/m100_forward_review_selection.py", flow)
        self.assertIn("if: steps.select.outcome == 'success'", flow)
        self.assertIn("review_selection.json", flow)
        self.assertNotIn("Select frozen real research runs from last seven days", flow)


if __name__ == "__main__":
    unittest.main()
