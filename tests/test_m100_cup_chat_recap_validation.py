"""Validate the SIX published historical chat decisions, not M100 accuracy."""
import copy
import json
from pathlib import Path
import unittest

from scripts.m100_cup_chat_recap_validation import validate_chat_cup_recap

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/matches/m100_2026_11_11_six_cup_chat_recap.json"


def source():
    # Explicit in-memory schema fixture; never amend the historical source.
    data = json.loads(SOURCE.read_bytes())
    data["match_count"] = len(data["fixtures"])
    return data


class M100CupChatRecapTests(unittest.TestCase):
    def test_legacy_committed_recap_without_denominator_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid_conversation_recap_status"):
            validate_chat_cup_recap(json.loads(SOURCE.read_bytes()))

    def test_six_real_scores_and_market_denominators_recomputed(self):
        result = validate_chat_cup_recap(source())
        self.assertEqual(result["status"], "SIX_CUP_CHAT_RECAP_RECOMPUTED_RESEARCH_ONLY")
        self.assertEqual(result["six_match_summary"]["n"], 6)
        self.assertEqual(result["six_match_summary"]["win1x2"], 4)
        self.assertEqual(result["six_match_summary"]["overunder2_5"], 5)
        self.assertEqual(result["six_match_summary"]["asian_n"], 5)
        self.assertEqual(result["six_match_summary"]["asian_w"], 5)
        self.assertEqual(result["six_match_summary"]["primary_score_exact"], 1)
        self.assertFalse(result["current_model_accuracy_validated"])
        self.assertFalse(result["weights_modified"])

    def test_005_misclassified_injury_claim_not_reused_as_prematch_input(self):
        data = source()
        row = next(r for r in data["fixtures"] if r["id"].endswith("sheffield-wednesday-accrington"))
        self.assertIn("Charlie Caton", row["observed"]["assessed_error"])
        self.assertNotIn("lineups", row["pre"])
        self.assertFalse(data["starting_lineups_as_predictions"])

    def test_score_edit_cannot_keep_old_market_grading(self):
        data = source()
        data["fixtures"][0]["score"] = [8, 0]
        with self.assertRaisesRegex(ValueError, "stored_chat_market_grade"):
            validate_chat_cup_recap(data)

    def test_stale_stored_aggregate_is_rejected(self):
        data = source()
        data["summary"]["win1x2"] = 6
        with self.assertRaisesRegex(ValueError, "stored_chat_recap_summary"):
            validate_chat_cup_recap(data)

    def test_missing_or_duplicate_match_not_counted(self):
        data = source()
        data["fixtures"].append(copy.deepcopy(data["fixtures"][0]))
        data["match_count"] += 1
        with self.assertRaisesRegex(ValueError, "invalid_or_duplicate_fixture"):
            validate_chat_cup_recap(data)

    def test_bad_original_handicap_sign_is_not_reclassified(self):
        data = source()
        data["fixtures"][4]["pre"]["asian"]["side"] = "home"
        with self.assertRaisesRegex(ValueError, "stored_chat_market_grade"):
            validate_chat_cup_recap(data)

    def test_no_unsupported_production_model_accuracy_promotion(self):
        for field in ("production_ready", "model_probability_snapshots_verified",
                      "bookmaker_bets_or_prices_verified",
                      "model_output_accuracy_improvement_claimed"):
            data = source()
            data[field] = True
            with self.subTest(field=field), self.assertRaisesRegex(
                    ValueError, "invalid_conversation_recap_status"):
                validate_chat_cup_recap(data)

    def test_no_lookahead_leak_from_report_into_original_pick(self):
        data = source()
        data["fixtures"][1]["pre"]["lineups"] = {"home": ["new"]}
        with self.assertRaisesRegex(ValueError, "postmatch_target_leaked"):
            validate_chat_cup_recap(data)

    def test_005_half_time_and_006_high_tail_not_called_model_accuracy(self):
        result = validate_chat_cup_recap(source())
        summary = result["six_match_summary"]
        self.assertEqual(summary["total_3_5_n"], 1)
        self.assertEqual(summary["total_3_5_w"], 0)
        self.assertEqual(summary["btts_n"], 2)
        self.assertEqual(summary["btts_w"], 1)
        self.assertFalse(result["bookmaker_prices_and_rois_verified"])


if __name__ == "__main__":
    unittest.main()
