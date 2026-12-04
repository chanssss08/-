import unittest

from scripts.compare_baselines_calibration import calibration, validate_backtest_report
from scripts.date_batches import iter_date_batches


class CalibrationTests(unittest.TestCase):
    def test_identical_probabilities_are_not_split_across_bins(self):
        predictions = []
        for i in range(25):
            predictions.append({
                "match_id": f"m{i:02d}",
                "actual": "H" if i % 2 == 0 else "A",
                "probabilities": {"H": 0.4, "D": 0.3, "A": 0.3},
            })
        report = calibration(predictions)
        for cls in ("H", "D", "A"):
            bins = report[cls]["bins"]
            self.assertEqual(sum(b["count"] for b in bins), len(predictions))
            # Every probability is tied, so a tie-aware implementation must keep
            # all rows in one bin rather than inventing artificial distinctions.
            self.assertEqual(len(bins), 1)
            self.assertEqual(bins[0]["count"], len(predictions))

    def test_rejects_probabilities_that_do_not_sum_to_one(self):
        prediction = {
            "match_id": "bad-1",
            "actual": "H",
            "probabilities": {"H": 0.5, "D": 0.3, "A": 0.3},
        }
        with self.assertRaisesRegex(ValueError, "sum to 1"):
            calibration([prediction])

    def test_rejects_non_finite_probability(self):
        prediction = {
            "match_id": "bad-2",
            "actual": "D",
            "probabilities": {"H": 0.5, "D": float("nan"), "A": 0.0},
        }
        with self.assertRaisesRegex(ValueError, "non-finite"):
            calibration([prediction])

    def test_rejects_invalid_actual_class(self):
        prediction = {
            "match_id": "bad-3",
            "actual": "X",
            "probabilities": {"H": 0.4, "D": 0.3, "A": 0.3},
        }
        with self.assertRaisesRegex(ValueError, "invalid actual class"):
            calibration([prediction])

    def test_empty_predictions_return_empty_bins_and_no_ece(self):
        report = calibration([])
        for cls in ("H", "D", "A"):
            self.assertEqual(report[cls]["bins"], [])
            self.assertIsNone(report[cls]["expected_calibration_error"])

    def test_backtest_report_rejects_duplicate_match_ids(self):
        p = {"match_id": "same", "date": "2024-01-01", "season": "2023-24", "league": "Test League", "actual": "H", "probabilities": {"H": 0.5, "D": 0.25, "A": 0.25}, "log_loss": 0.693147, "brier": 0.375}
        with self.assertRaisesRegex(ValueError, "duplicate match_id"):
            validate_backtest_report({"predictions": [p, dict(p)]}, "test")

    def test_backtest_report_rejects_invalid_loss(self):
        p = {"match_id": "bad-loss", "date": "2024-01-01", "season": "2023-24", "league": "Test League", "actual": "H", "probabilities": {"H": 0.5, "D": 0.25, "A": 0.25}, "log_loss": float("inf"), "brier": 0.375}
        with self.assertRaisesRegex(ValueError, "invalid log_loss"):
            validate_backtest_report({"predictions": [p]}, "test")

    def test_backtest_report_rejects_invalid_brier(self):
        p = {"match_id": "bad-brier", "date": "2024-01-01", "season": "2023-24", "league": "Test League", "actual": "H", "probabilities": {"H": 0.5, "D": 0.25, "A": 0.25}, "log_loss": 0.693147, "brier": 2.1}
        with self.assertRaisesRegex(ValueError, "invalid Brier"):
            validate_backtest_report({"predictions": [p]}, "test")

    def test_backtest_report_rejects_loss_inconsistent_with_probabilities(self):
        p = {"match_id": "bad-loss-mismatch", "date": "2024-01-01", "season": "2023-24", "league": "Test League", "actual": "H", "probabilities": {"H": 0.5, "D": 0.25, "A": 0.25}, "log_loss": 1.0, "brier": 0.375}
        with self.assertRaisesRegex(ValueError, "log_loss does not match"):
            validate_backtest_report({"predictions": [p]}, "test")

    def test_backtest_report_rejects_brier_inconsistent_with_probabilities(self):
        p = {"match_id": "bad-brier-mismatch", "date": "2024-01-01", "season": "2023-24", "league": "Test League", "actual": "H", "probabilities": {"H": 0.5, "D": 0.25, "A": 0.25}, "log_loss": 0.6931471805599453, "brier": 0.5}
        with self.assertRaisesRegex(ValueError, "Brier score does not match"):
            validate_backtest_report({"predictions": [p]}, "test")



class DateBatchTests(unittest.TestCase):
    def test_batches_are_chronological_and_keep_same_day_fixtures_together(self):
        rows = [
            {"date": "2024-01-02", "match_id": "later-a"},
            {"date": "2024-01-01", "match_id": "early"},
            {"date": "2024-01-02", "match_id": "later-b"},
        ]
        batches = list(iter_date_batches(rows))
        self.assertEqual([date for date, _ in batches], ["2024-01-01", "2024-01-02"])
        self.assertEqual([r["match_id"] for r in batches[0][1]], ["early"])
        self.assertEqual({r["match_id"] for r in batches[1][1]}, {"later-a", "later-b"})

    def test_empty_rows_yield_no_batches(self):
        self.assertEqual(list(iter_date_batches([])), [])


if __name__ == "__main__":
    unittest.main()
