"""Replay the committed forward queue at later as-of clocks without scores."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.m100_forward_lifecycle_freshness import assess_freshness, main

SAMPLE = Path(__file__).resolve().parent / "fixtures/m100_forward_lifecycle_snapshot_20261025.json"
CLOCK = "2026-10-26T16:26:00Z"


def old_report():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


class PublishedLifecycleFreshnessTests(unittest.TestCase):
    def test_real_report_has_17_due_and_two_still_future(self):
        result = assess_freshness(old_report(), asof_utc=CLOCK)
        self.assertEqual(result["status"], "STALE_LIFECYCLE_SNAPSHOT_RECHECK_DUE")
        self.assertEqual(result["original_selected_distinct_fixtures"], 34)
        self.assertEqual(result["original_internally_scored_unverified"], 15)
        self.assertEqual(result["original_unresolved"], 19)
        self.assertEqual(result["due_for_original_90min_evidence_recheck"], 17)
        self.assertEqual(result["misleading_past_not_started_statuses"], 17)
        self.assertEqual(result["not_yet_kicked_off_at_assessment"], 2)
        self.assertEqual(len(set(result["due_fixture_ids"])), 17)
        self.assertFalse(result["actual_scores_changed"])
        self.assertFalse(result["forecasts_rewritten"])
        self.assertFalse(result["official_accuracy_authorized"])

    def test_original_clock_has_no_overdue(self):
        obj = old_report()
        a = assess_freshness(obj, asof_utc=obj["evaluated_at_utc"])
        self.assertEqual(a["due_for_original_90min_evidence_recheck"], 0)
        self.assertEqual(a["not_yet_kicked_off_at_assessment"], 19)

    def test_later_clock_has_all_19_due(self):
        a = assess_freshness(old_report(), asof_utc="2026-10-27T01:00:00Z")
        self.assertEqual(a["due_for_original_90min_evidence_recheck"], 19)
        self.assertEqual(a["original_internally_scored_unverified"], 15)

    def test_reject_future_evaluation_and_unaware_time(self):
        with self.assertRaisesRegex(ValueError, "future"):
            assess_freshness(old_report(), asof_utc="2026-10-25T00:00:00Z")
        with self.assertRaises(ValueError):
            assess_freshness(old_report(), asof_utc="2026-10-26T16:26:00")

    def test_reject_score_invention_and_production_promotion(self):
        r = old_report()
        next_pending = next(x for x in r["fixtures"] if x["lifecycle"] == "NOT_KICKED_OFF")
        next_pending["eligible_for_score"] = True
        with self.assertRaisesRegex(ValueError, "unscored_fixture"):
            assess_freshness(r, asof_utc=CLOCK)
        r = old_report()
        r["production_ready"] = True
        with self.assertRaisesRegex(ValueError, "production_promoted"):
            assess_freshness(r, asof_utc=CLOCK)

    def test_reject_duplicate_identity_changed_denominator_and_invalid_guard(self):
        r = old_report()
        r["fixtures"][0]["match_id"] = r["fixtures"][1]["match_id"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            assess_freshness(r, asof_utc=CLOCK)
        r = old_report()
        r["selected_distinct_fixtures"] = 33
        with self.assertRaisesRegex(ValueError, "denominator"):
            assess_freshness(r, asof_utc=CLOCK)
        r = old_report()
        pending = next(x for x in r["fixtures"] if x["lifecycle"] == "NOT_KICKED_OFF")
        pending["fulltime_evidence_recheck_not_before_utc"] = pending["kickoff_utc"]
        with self.assertRaisesRegex(ValueError, "plus_two_hours"):
            assess_freshness(r, asof_utc=CLOCK)

    def test_cli_strict_writes_review_queue_but_never_scores(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "freshness.json"
            rc = main(["--snapshot", str(SAMPLE), "--output", str(output),
                       "--asof-utc", CLOCK, "--strict-overdue"])
            self.assertEqual(rc, 2)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["due_for_original_90min_evidence_recheck"], 17)
            self.assertFalse(result["production_ready"])
            self.assertEqual(len(result["snapshot_sha256"]), 64)
            with self.assertRaises(SystemExit):
                main(["--snapshot", str(SAMPLE), "--output", str(output),
                      "--asof-utc", CLOCK])


if __name__ == "__main__":
    unittest.main()
