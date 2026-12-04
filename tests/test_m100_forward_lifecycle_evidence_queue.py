"""Regression checks for overdue evidence gaps in the forward review queue.

Fixtures with missing postmatch evidence must not disappear from due reviews;
fixtures missing original frozen indexes must never receive a guessed kickoff.
"""
from __future__ import annotations
from collections import Counter
import copy
import json
from pathlib import Path
import unittest

from scripts.m100_forward_lifecycle_freshness import assess_freshness

SNAPSHOT = (Path(__file__).resolve().parent /
            "fixtures/m100_forward_lifecycle_snapshot_20261025.json")
AFTER_ALL = "2026-10-27T01:00:00Z"


def one_modified_case(stage):
    original = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    row = next(x for x in original["fixtures"] if x["lifecycle"] == "NOT_KICKED_OFF")
    mid = row["match_id"]
    row["lifecycle"] = stage
    original["lifecycle_counts"] = dict(Counter(x["lifecycle"] for x in original["fixtures"]))
    return original, row, mid


class ForwardEvidenceQueueTests(unittest.TestCase):
    def test_real_original_snapshot_17_due_unmodified(self):
        original = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        got = assess_freshness(original, asof_utc="2026-10-26T16:26:00Z")
        self.assertEqual(got["due_for_original_90min_evidence_recheck"], 17)
        self.assertEqual(got["due_due_to_missing_or_blocked_evidence"], 0)
        self.assertEqual(got["frozen_indexes_missing_kickoff_count"], 0)

    def test_missing_review_artifact_not_silently_omitted(self):
        snapshot, row, mid = one_modified_case("POSTMATCH_REVIEW_ARTIFACT_MISSING")
        report = assess_freshness(snapshot, asof_utc=AFTER_ALL)
        self.assertEqual(report["due_for_original_90min_evidence_recheck"], 19)
        self.assertEqual(report["due_due_to_missing_or_blocked_evidence"], 1)
        self.assertIn(mid, report["due_fixture_ids"])
        self.assertFalse(report["official_accuracy_authorized"])

    def test_evidence_blocked_fixture_still_gets_recheck(self):
        for state in ("FROZEN_OR_RESULT_EVIDENCE_BLOCKED",
                      "NOT_SCORED_OR_INCOMPLETE_EVIDENCE"):
            with self.subTest(state=state):
                snapshot, row, mid = one_modified_case(state)
                out = assess_freshness(snapshot, asof_utc=AFTER_ALL)
                self.assertIn(mid, out["due_fixture_ids"])
                self.assertEqual(out["due_due_to_missing_or_blocked_evidence"], 1)

    def test_source_pending_after_guard_still_gets_recheck(self):
        snapshot, row, mid = one_modified_case("90MIN_FINAL_SOURCE_NOT_CONFIRMED")
        snapshot["fixtures"] = [row]
        snapshot["selected_distinct_fixtures"] = 1
        snapshot["internally_scored_fixtures"] = 0
        snapshot["unresolved_selected_fixtures"] = 1
        snapshot["lifecycle_counts"] = {"90MIN_FINAL_SOURCE_NOT_CONFIRMED": 1}
        snapshot["evaluated_at_utc"] = "2026-10-27T00:00:00Z"
        out = assess_freshness(snapshot, asof_utc=AFTER_ALL)
        self.assertEqual(out["due_for_original_90min_evidence_recheck"], 1)
        self.assertEqual(out["due_due_to_missing_or_blocked_evidence"], 1)
        self.assertIn(mid, out["due_fixture_ids"])
        self.assertFalse(out["production_ready"])

    def test_source_pending_before_fulltime_guard_fails_closed(self):
        snapshot, row, mid = one_modified_case("90MIN_FINAL_SOURCE_NOT_CONFIRMED")
        with self.assertRaisesRegex(ValueError, "pending_claimed_before"):
            assess_freshness(snapshot, asof_utc=AFTER_ALL)

    def test_original_freeze_unavailable_has_no_invented_kickoff(self):
        snapshot, row, mid = one_modified_case("ORIGINAL_FROZEN_INDEX_UNAVAILABLE")
        row["kickoff_utc"] = None
        row.pop("fulltime_evidence_recheck_not_before_utc", None)
        out = assess_freshness(snapshot, asof_utc=AFTER_ALL)
        self.assertEqual(out["frozen_indexes_missing_kickoff_count"], 1)
        self.assertEqual(out["frozen_indexes_to_restore"], [mid])
        self.assertEqual(out["due_for_original_90min_evidence_recheck"], 18)
        self.assertEqual(out["original_unresolved"], 19)
        self.assertFalse(out["forecasts_rewritten"])

    def test_original_freeze_with_fabricated_time_blocked(self):
        snapshot, row, mid = one_modified_case("ORIGINAL_FROZEN_INDEX_UNAVAILABLE")
        with self.assertRaisesRegex(ValueError, "must_not_invent_kickoff"):
            assess_freshness(snapshot, asof_utc=AFTER_ALL)

    def test_unknown_state_rejected_not_hidden_in_other_pending(self):
        snapshot, row, mid = one_modified_case("SOME_FUTURE_UNVERIFIED_SUCCESS")
        with self.assertRaisesRegex(ValueError, "unknown_unscored_lifecycle_stage"):
            assess_freshness(snapshot, asof_utc=AFTER_ALL)


if __name__ == "__main__":
    unittest.main()
