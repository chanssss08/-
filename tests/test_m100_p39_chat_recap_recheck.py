"""P3.9 synthetic chat-audit test vectors, never invented live prediction history."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from scripts.m100_p39_chat_recap_recheck import audit_recap, main, git_blob_sha


def sample():
    scores = [(0, 1, "A"), (2, 1, "H"), (4, 0, "H"), (0, 0, "D")]
    asian = ["SANTOS_MINUS_0_25_CAUTIOUS",
             "FLAMENGO_MINUS_1_5_PREFERRED_OVER_MINUS_1_75",
             "CORINTHIANS_MINUS_0_5_CAUTIOUS",
             "HOME_DRAW_NO_BET_PREFERRED_OVER_MINUS_0_25"]
    picks = ["A", "H", "H", "H"]
    totals = ["OVER_2_5_LEAN", "OVER_2_5_LEAN",
              "TWO_TO_THREE_GOALS_NO_STRONG_BINARY_OU_DIRECTION", "OVER_2_5_LEAN"]
    score_options = [["1-1", "1-2"], ["2-0", "3-0", "2-1"],
                     ["1-0", "1-1", "2-1"], ["1-1", "2-1"]]
    rows = []
    for i, (h, a, outcome) in enumerate(scores):
        rows.append({
            "number": f"{i+1:03d}",
            "actual": {"home_goals": h, "away_goals": a, "one_x_two": outcome,
                       "total_goals": h+a, "over_2_5": h+a >= 3,
                       "both_teams_score": h > 0 and a > 0},
            "final_chat_pre_match": {
                "primary_direction": picks[i], "direction_wording_ambiguous": i == 3,
                "asian": asian[i], "scorelines": score_options[i], "total": totals[i]},
        })
    return {"scope": "chat_postmatch_research_only",
            "prediction_provenance": {
                "raw_frozen_prediction_file_verified": False,
                "original_prediction_signed_timestamp_verified": False,
                "prediction_text_reconstructed_from_current_conversation": True,
                "metrics_are_descriptive_only": True},
            "matches": rows,
            "summary": {"1x2_primary_hits": 3, "strict_binary_over25_hits": 1,
                        "strict_binary_over25_decisions": 3,
                        "exact_scoreline_covered": 1}}


class P39ChatAuditTests(unittest.TestCase):
    def test_score_and_settlements(self):
        result = audit_recap(sample())
        self.assertEqual(result["counts"]["primary_1x2"], "3/4")
        self.assertEqual(result["counts"]["over_2_5_explicit"], "1/3")
        self.assertEqual(result["counts"]["scoreline_covered"], "1/4")
        self.assertFalse(result["brier_scored"])
        self.assertEqual(result["matches"][3]["asian_reference_settlement"][1]["settlement"],
                         "half_loss")

    def test_bad_score_or_summary_rejected(self):
        report = sample()
        report["matches"][0]["actual"]["total_goals"] = 4
        with self.assertRaisesRegex(ValueError, "p39_outcome_label_mismatch"):
            audit_recap(report)
        report = sample()
        report["summary"]["1x2_primary_hits"] = 4
        with self.assertRaisesRegex(ValueError, "p39_prior_recap_aggregate_mismatch"):
            audit_recap(report)

    def test_fabricated_frozen_timestamp_rejected(self):
        report = sample()
        report["prediction_provenance"]["original_prediction_signed_timestamp_verified"] = True
        with self.assertRaises(ValueError):
            audit_recap(report)

    def test_prior_line_change_fails_closed(self):
        report = sample()
        report["matches"][0]["final_chat_pre_match"]["asian"] = "SANTOS_MINUS_0_5"
        with self.assertRaises(ValueError):
            audit_recap(report)

    def test_old_report_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.json"
            out.write_text("old", encoding="utf-8")
            self.assertEqual(main(["--source", str(Path(tmp) / "missing"),
                                   "--output", str(out)]), 2)
            self.assertEqual(out.read_text(encoding="utf-8"), "old")

    def test_git_blob_vector(self):
        self.assertEqual(git_blob_sha(b"abc"),
                         hashlib.sha1(b"blob 3" + bytes([0]) + b"abc").hexdigest())


if __name__ == "__main__":
    unittest.main()
