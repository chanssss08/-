"""Standalone research block-resampling controls; synthetic fixtures only."""
import copy
from datetime import date, timedelta
import unittest

from m100_paired_block_uncertainty import METRICS, paired_day_block_intervals


def rows(days=25, per_day=3):
    result = []
    for d in range(days):
        day = (date(2025, 8, 1) + timedelta(days=d)).isoformat()
        for i in range(per_day):
            base = {k: (1.3 if k in ("log_loss", "scoreline_log_loss")
                        else int(i % 2 == 0) if k == "single_choice_accuracy"
                        else .50) for k in METRICS}
            candidate = {
                k: (base[k] if k == "single_choice_accuracy" else v - .04)
                for k, v in base.items()}
            result.append({
                "match_id": f"id{d}-{i}", "date": day,
                "per_variant": {"baseline": base, "pooled": candidate}})
    return result


def compare(data, **kwargs):
    return paired_day_block_intervals(
        data, reference="baseline", candidate="pooled",
        **{"replicates": 200, **kwargs})


class BlockResearchTests(unittest.TestCase):
    def test_paired_market_deltas_and_nonpromotion(self):
        data = rows()
        before = copy.deepcopy(data)
        result = compare(data)
        self.assertEqual(result["fixtures"], 75)
        self.assertEqual(result["calendar_day_blocks"], 25)
        self.assertAlmostEqual(result["candidate_minus_reference"]["log_loss"], -.04)
        self.assertEqual(result["candidate_minus_reference"]["single_choice_accuracy"], 0)
        self.assertTrue(result["all_proper_scores_upper_interval_below_zero"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["model_promoted"])
        self.assertEqual(data, before)

    def test_reordering_keeps_seeded_result(self):
        data = rows()
        self.assertEqual(compare(data), compare(list(reversed(data))))

    def test_cannot_duplicate_fixture_id(self):
        data = rows()
        data[1]["match_id"] = data[0]["match_id"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            compare(data)

    def test_complete_asian_market_scores_required(self):
        data = rows()
        del data[3]["per_variant"]["pooled"][METRICS[-1]]
        with self.assertRaisesRegex(ValueError, "complete_market"):
            compare(data)

    def test_both_predeclared_arms_required(self):
        data = rows()
        del data[3]["per_variant"]["pooled"]
        with self.assertRaisesRegex(ValueError, "missing_fixed"):
            compare(data)

    def test_nonfinite_scores_fail_closed(self):
        data = rows()
        data[0]["per_variant"]["pooled"]["log_loss"] = float("nan")
        with self.assertRaisesRegex(ValueError, "complete_market"):
            compare(data)

    def test_fractional_per_fixture_accuracy_is_rejected(self):
        data = rows()
        data[0]["per_variant"]["pooled"]["single_choice_accuracy"] = .5
        with self.assertRaisesRegex(ValueError, "complete_market"):
            compare(data)

    def test_at_least_twenty_distinct_calendar_blocks(self):
        with self.assertRaisesRegex(ValueError, "calendar_blocks"):
            compare(rows(days=15, per_day=5))

    def test_at_least_sixty_paired_fixtures(self):
        with self.assertRaisesRegex(ValueError, "fixtures"):
            compare(rows(days=25, per_day=2))

    def test_identical_predictions_never_get_false_robust_gain(self):
        data = rows()
        for r in data:
            r["per_variant"]["pooled"] = copy.deepcopy(r["per_variant"]["baseline"])
        out = compare(data)
        self.assertFalse(out["all_proper_scores_upper_interval_below_zero"])
        self.assertTrue(all(out["interval_includes_zero"].values()))

    def test_reject_poisoned_bootstrap_parameters(self):
        for value in (0, True, 100, 10000):
            with self.subTest(value=value), self.assertRaises(ValueError):
                compare(rows(), replicates=value)
        with self.assertRaises(ValueError):
            paired_day_block_intervals(rows(), reference="pooled", candidate="pooled")

    def test_date_blocks_include_same_day_fixture_clustering(self):
        data = rows()
        for r in data:
            if r["date"].endswith(("01", "02", "03", "04", "05")):
                r["per_variant"]["pooled"]["log_loss"] += .25
        result = compare(data)
        self.assertEqual(result["calendar_day_blocks"], 25)
        self.assertGreater(result["candidate_minus_reference"]["log_loss"], -.04)


if __name__ == "__main__":
    unittest.main()
