"""P0 fail-closed draw-choice and result-versus-xG review regression tests."""
import copy
import unittest

from postmatch_snapshot_audit import audit_frozen_predictions
from postmatch_process_audit import audit_result_and_process

CUTOFF = "2026-11-10T00:00:00Z"


def row(mid="m1", pick="H", actual="D", xgh=None, xga=None):
    obj = dict(match_id=mid, kickoff_utc="2026-11-08T12:00:00Z",
               frozen_at_utc="2026-11-08T11:00:00Z",
               source_verified_at_utc="2026-11-08T10:00:00Z",
               source_body_sha256="a" * 64,
               prediction={"direction": pick}, actual=actual)
    if xgh is not None:
        obj["postmatch_xg"] = dict(
            match_id=mid, home=xgh, away=xga, retrieved_at_utc="2026-11-09T12:00:00Z",
            source_body_sha256="b" * 64)
    return obj


class P0ProcessAudit(unittest.TestCase):
    def test_wrong_result_can_have_supportive_process(self):
        result = audit_result_and_process([row(xgh=2.5, xga=0.6)], cutoff_utc=CUTOFF)
        self.assertEqual(result["status"], "UNVERIFIED_RESEARCH_PROCESS_AUDIT")
        self.assertEqual(result["process_counts"]["miss_process_support"], 1)
        self.assertEqual(result["direction_accuracy"], 0)
        self.assertFalse(result["production_ready"])

    def test_right_result_may_contradict_process(self):
        result = audit_result_and_process(
            [row(pick="H", actual="H", xgh=0.4, xga=1.6)], cutoff_utc=CUTOFF)
        self.assertEqual(result["process_counts"]["hit_process_disagree"], 1)

    def test_missing_xg_is_not_filled(self):
        rows = [row(), row(mid="m2", pick="D", actual="D", xgh=1.1, xga=1.0)]
        before = copy.deepcopy(rows)
        result = audit_result_and_process(rows, cutoff_utc=CUTOFF)
        self.assertEqual(result["postmatch_xg_unassessed"], 1)
        self.assertEqual(result["process_counts"]["ambiguous_similar_xg"], 1)
        self.assertFalse(result["full_process_coverage"])
        self.assertEqual(rows, before)

    def test_invalid_xg_fails_whole_batch_no_partial_success(self):
        for bad in (float("nan"), True, -1, 24):
            with self.subTest(bad=bad):
                result = audit_result_and_process(
                    [row(), row(mid="m2", xgh=bad, xga=1)], cutoff_utc=CUTOFF)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertEqual(result["scored_matches"], 0)

    def test_cross_fixture_xg_cannot_be_reused(self):
        bad = row(xgh=1, xga=1)
        bad["postmatch_xg"]["match_id"] = "another-match"
        result = audit_result_and_process([bad], cutoff_utc=CUTOFF)
        self.assertEqual(result["status"], "BLOCKED")

    def test_in_play_xg_does_not_count_as_postmatch(self):
        bad = row(xgh=1, xga=1)
        bad["postmatch_xg"]["retrieved_at_utc"] = "2026-11-08T12:30:00Z"
        result = audit_result_and_process([bad], cutoff_utc=CUTOFF)
        self.assertEqual(result["status"], "BLOCKED")

    def test_no_pre_kickoff_xg_provenance(self):
        bad = row(xgh=1, xga=1)
        bad["postmatch_xg"]["retrieved_at_utc"] = "2026-11-08T11:00:00Z"
        result = audit_result_and_process([bad], cutoff_utc=CUTOFF)
        self.assertEqual(result["status"], "BLOCKED")

    def test_duplicate_or_late_freeze_blocks(self):
        self.assertEqual(
            audit_result_and_process([row(), row()], cutoff_utc=CUTOFF)["status"], "BLOCKED")
        bad = row()
        bad["frozen_at_utc"] = "2026-11-08T13:00:00Z"
        self.assertEqual(audit_result_and_process([bad], cutoff_utc=CUTOFF)["status"], "BLOCKED")

    def test_draw_choice_counts_are_not_draw_probability_calibration(self):
        result = audit_frozen_predictions(
            [row(), row("m2", "D", "D"), row("m3", "D", "H")], cutoff_utc=CUTOFF)
        metrics = result["draw_choice_diagnostics"]
        self.assertEqual(metrics["actual_draws"], 2)
        self.assertEqual(metrics["predicted_draws"], 2)
        self.assertEqual(metrics["correct_draws"], 1)
        self.assertEqual(metrics["missed_draws"], 1)
        self.assertEqual(metrics["false_draw_choices"], 1)
        self.assertEqual(metrics["draw_recall"], 0.5)
        self.assertEqual(metrics["draw_precision"], 0.5)
        self.assertFalse(metrics["probability_calibration_assessed"])

    def test_invalid_margin_fails_closed(self):
        result = audit_result_and_process([row()], cutoff_utc=CUTOFF, dominance_margin=0)
        self.assertEqual(result["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
