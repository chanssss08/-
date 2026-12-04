"""P3.4 source-runner receipts must prove the original 45-body 3,657-game gate."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.m100_p34_source_replay_gate import (
    ACCEPTED, CANDIDATES, run_p34_full_source_replay, verify_p31_receipt,
)

from test_m100_p36_receipt_integrity import valid_p31_receipt


def valid_receipt():
    receipt = valid_p31_receipt()
    receipt.update({
        "status": ACCEPTED,
        "original_gzip_bodies_verified": 45,
        "original_xg_rows_verified": 14635,
        "same_fixture_original_cases": 3657,
        "same_source_original_1x2_and_five_markets_crosschecked": True,
        "same_matrix_over_and_btts_graded_against_original_p29": True,
        "new_weights_fitted_from_eight_game_postmatch_review": False,
        "authenticated_original_publisher_prematch_availability": False,
        "official_live_model_modified": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
        "three_predeclared_candidates": list(CANDIDATES),
    })
    return receipt


class P34SourceReplayGateTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.script = self.root / "scripts/m100_p31_full_archive_goal_shape_replay.py"
        self.script.parent.mkdir(parents=True)
        self.script.write_text("# isolated subprocess mock only\n", encoding="utf-8")
        self.data = self.root / "data/matches"
        self.data.mkdir(parents=True)
        self.output = self.root / "p31-new.json"

    def success(self, command, **kwargs):
        self.assertEqual(kwargs["timeout"], 7200)
        self.assertIn("--data-root", command)
        self.assertIn("--output", command)
        self.assertEqual(command[command.index("--output") + 1], str(self.output))
        self.output.write_text(json.dumps(valid_receipt()), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "research_only", "")

    def test_accepts_complete_three_candidate_original_source_receipt(self):
        self.assertEqual(verify_p31_receipt(valid_receipt()),
                         (True, "p34_p31_original_source_replay_and_scorecards_checked"))

    def test_actual_subprocess_zero_plus_full_receipt_required(self):
        with patch("scripts.m100_p34_source_replay_gate.subprocess.run", side_effect=self.success) as run:
            out = run_p34_full_source_replay(self.root, data_root=self.data,
                                             output=self.output, reference_p22=self.root / "mirror.json")
        self.assertEqual(out["returncode"], 0)
        self.assertEqual(out["verified_same_fixture_cases"], 3657)
        self.assertEqual(out["verified_archive_bodies"], 45)
        self.assertEqual(out["selection_recommendation"], "NO_CALL")
        self.assertFalse(out["production_ready"])
        self.assertIn("--reference-p22", run.call_args.args[0])

    def test_p37_weighted_league_score_tamper_blocks_full_receipt(self):
        x = valid_receipt()
        x["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"][
            "by_period"]["2024_25"]["by_league"]["england_premier_league"][
                "proper_scores"]["joint"]["over_btts_fourclass_brier"] += .07
        ok, reason = verify_p31_receipt(x)
        self.assertFalse(ok)
        self.assertEqual(reason, "p37_weighted_proper_score_inconsistent")

    def test_p37_bootstrap_claim_does_not_impersonate_forward_proof(self):
        x = valid_receipt()
        x["fourclass_over_under_btts_and_unilateral_tail_scores"]["goals_only"][
            "by_period"]["2026_27_partial"]["paired_calendar_day_uncertainty"][
                "descriptive_not_independent_forward_significance"] = False
        ok, reason = verify_p31_receipt(x)
        self.assertFalse(ok)
        self.assertEqual(reason, "p37_invalid_day_block_sampling_provenance")

    def test_status_only_without_original_source_counts_rejected(self):
        self.assertFalse(verify_p31_receipt({"status": ACCEPTED})[0])

    def test_boolean_source_count_not_interpreted_as_integer(self):
        x = valid_receipt()
        x["original_gzip_bodies_verified"] = True
        self.assertFalse(verify_p31_receipt(x)[0])

    def test_missing_candidate_or_period_rejected(self):
        x = valid_receipt()
        del x["fourclass_over_under_btts_and_unilateral_tail_scores"]["goals_only"]
        self.assertFalse(verify_p31_receipt(x)[0])
        y = valid_receipt()
        del y["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2025_26"]
        self.assertFalse(verify_p31_receipt(y)[0])

    def test_nested_malformed_scorecard_types_rejected_without_crashing(self):
        for field, invalid in (("pooled", None), ("pooled", 31),
                               ("by_period", None), ("by_period", [])):
            with self.subTest(field=field, invalid=invalid):
                x = valid_receipt()
                x["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"][field] = invalid
                ok, reason = verify_p31_receipt(x)
                self.assertFalse(ok)
                self.assertTrue(reason.startswith("p34_"))

    def test_missing_one_period_cohort_rejected(self):
        x = valid_receipt()
        x["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2026_27_partial"]["fixtures"] = 290
        self.assertFalse(verify_p31_receipt(x)[0])

    def test_production_or_prematch_source_claim_rejected(self):
        for field, wrong in (("production_ready", True),
                             ("official_live_model_modified", True),
                             ("authenticated_original_publisher_prematch_availability", True)):
            with self.subTest(field=field):
                x = valid_receipt()
                x[field] = wrong
                self.assertFalse(verify_p31_receipt(x)[0])

    def test_nonzero_exit_even_with_valid_receipt_rejected(self):
        def failed(command, **kwargs):
            self.output.write_text(json.dumps(valid_receipt()), encoding="utf-8")
            return subprocess.CompletedProcess(command, 1, "", "P31 blocked")
        with patch("scripts.m100_p34_source_replay_gate.subprocess.run", side_effect=failed):
            out = run_p34_full_source_replay(self.root, data_root=self.data, output=self.output)
        self.assertEqual(out["returncode"], 1)
        self.assertEqual(out["reason"], "p34_original_source_replay_process_failed")
        self.assertEqual(out["verified_archive_bodies"], 0)

    def test_blocked_child_report_rejected(self):
        def blocked(command, **kwargs):
            self.output.write_text(json.dumps({"status": "BLOCKED"}), encoding="utf-8")
            return subprocess.CompletedProcess(command, 1, "", "")
        with patch("scripts.m100_p34_source_replay_gate.subprocess.run", side_effect=blocked):
            out = run_p34_full_source_replay(self.root, data_root=self.data, output=self.output)
        self.assertEqual(out["returncode"], 1)

    def test_malformed_json_or_no_report_fails(self):
        for content, reason in (("bad{", "p34_invalid_original_source_replay_json"),
                                (None, "p34_original_source_replay_report_not_created")):
            with self.subTest(content=content):
                if self.output.exists():
                    self.output.unlink()
                def fake(command, **kwargs):
                    if content is not None:
                        self.output.write_text(content, encoding="utf-8")
                    return subprocess.CompletedProcess(command, 0, "", "")
                with patch("scripts.m100_p34_source_replay_gate.subprocess.run", side_effect=fake):
                    out = run_p34_full_source_replay(self.root, data_root=self.data, output=self.output)
                self.assertEqual(out["reason"], reason)

    def test_preexisting_report_cannot_be_overwritten(self):
        self.output.write_text("untouched", encoding="utf-8")
        with patch("scripts.m100_p34_source_replay_gate.subprocess.run") as run:
            out = run_p34_full_source_replay(self.root, data_root=self.data, output=self.output)
        self.assertEqual(out["returncode"], 2)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "untouched")
        run.assert_not_called()

    def test_missing_script_or_data_fails_before_subprocess(self):
        self.script.unlink()
        self.assertIn("runner_missing", run_p34_full_source_replay(
            self.root, data_root=self.data, output=self.output)["reason"])
        self.script.write_text("# mock\n", encoding="utf-8")
        self.assertIn("directory_missing", run_p34_full_source_replay(
            self.root, data_root=self.root / "no data", output=self.output)["reason"])

    def test_timeout_and_launch_error_fail_closed(self):
        for failure, snippet in ((subprocess.TimeoutExpired("cmd", 7200), "timeout"),
                                 (OSError("fail"), "unavailable")):
            with self.subTest(failure=failure):
                with patch("scripts.m100_p34_source_replay_gate.subprocess.run", side_effect=failure):
                    out = run_p34_full_source_replay(self.root, data_root=self.data, output=self.output)
                self.assertEqual(out["returncode"], 1)
                self.assertIn(snippet, out["reason"])


if __name__ == "__main__":
    unittest.main()
