"""No-network full-period M100 goal-tail paired research audit."""
import copy
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from scripts.m100_total_tail_paired_replay import (
    EVENTS, SCENARIOS, grade_total, evaluate_archive_tails, main)
from test_m100_archive_challenger_benchmark import synthetic


class TotalTailPairedTests(unittest.TestCase):
    def test_same_fixture_counts_and_deterministic_source_order(self):
        rows = synthetic(138)
        original = copy.deepcopy(rows)
        settings = {
            "leagues": ("england_premier_league",),
            "history_start": "2022-01-01",
            "evaluation_start": "2022-03-10",
            "evaluation_end": "2022-05-16",
        }
        report = evaluate_archive_tails(rows, **settings)
        self.assertGreater(report["scored_distinct_fixture_count"], 30)
        self.assertEqual(rows, original)
        self.assertEqual(report, evaluate_archive_tails(
            list(reversed(rows)), **settings))
        self.assertTrue(report["same_fixture_set_for_all_scenarios"])
        self.assertFalse(report["fixed_match_batch_limit_used"])
        self.assertFalse(report["parameters_refitted_or_promoted"])
        self.assertFalse(report["untouched_prospective_holdout_verified"])
        self.assertFalse(report["production_ready"])
        n = report["scored_distinct_fixture_count"]
        self.assertTrue(all(v["matches"] == n for v in
                        report["overall"]["scenarios"].values()))
        self.assertEqual(set(report["overall"]["scenarios"]), set(SCENARIOS))

    def test_eight_plus_is_not_omitted_or_made_exact_eight(self):
        scores = grade_total(2.75, 12)
        for v in scores.values():
            self.assertGreater(v["category_log_loss"], 0)
            self.assertEqual(v["events"]["eight_plus"]["actual"], 1)
            self.assertEqual(v["events"]["six_plus"]["actual"], 1)
            self.assertEqual(v["events"]["four_plus"]["actual"], 1)
            self.assertEqual(v["events"]["zero"]["actual"], 0)
        same = grade_total(2.75, 8)
        self.assertEqual(scores, same)  # both scores are intentionally 8+ censored

    def test_zero_total_mean_has_finite_floor_when_outcome_is_large(self):
        losses = grade_total(0, 9)
        for v in losses.values():
            self.assertAlmostEqual(v["category_log_loss"],
                                   -math.log(1e-15), places=10)
            self.assertEqual(v["events"]["zero"]["p"], 1)
            self.assertEqual(v["events"]["eight_plus"]["p"], 0)

    def test_last_target_day_measured_xg_does_not_enter_own_forecast(self):
        rows = synthetic(145)
        args = {
            "leagues": ("england_premier_league",),
            "history_start": "2022-01-01",
            "evaluation_start": "2022-03-10",
            "evaluation_end": "2022-05-18",
        }
        a = evaluate_archive_tails(rows, **args)
        poisoned = copy.deepcopy(rows)
        target = next(r for r in poisoned if r["date"] == "2022-05-18")
        target["home_xg"] = 12.0
        target["away_xg"] = 0.0
        b = evaluate_archive_tails(poisoned, **args)
        self.assertEqual(a, b)

    def test_changing_last_target_result_changes_grading_not_prior_xg(self):
        rows = synthetic(145)
        args = {
            "leagues": ("england_premier_league",),
            "history_start": "2022-01-01",
            "evaluation_start": "2022-03-10",
            "evaluation_end": "2022-05-18",
        }
        a = evaluate_archive_tails(rows, **args)
        rows2 = copy.deepcopy(rows)
        target = next(r for r in rows2 if r["date"] == "2022-05-18")
        target["home_goals"] = 13
        target["away_goals"] = 0
        b = evaluate_archive_tails(rows2, **args)
        self.assertEqual(a["evaluated_fixture_membership_sha256"],
                         b["evaluated_fixture_membership_sha256"])
        self.assertEqual(a["scored_distinct_fixture_count"],
                         b["scored_distinct_fixture_count"])
        self.assertNotEqual(a["overall"], b["overall"])

    def test_duplicate_and_malformed_measured_source_fails_closed(self):
        rows = synthetic(140)
        with self.assertRaisesRegex(ValueError, "duplicate_understat_fixture"):
            evaluate_archive_tails(rows + [copy.deepcopy(rows[0])],
                leagues=("england_premier_league",),
                history_start="2022-01-01",
                evaluation_start="2022-03-10",
                evaluation_end="2022-05-18")
        rows[2]["home_xg"] = float("nan")
        with self.assertRaisesRegex(ValueError, "invalid_measured_xg"):
            evaluate_archive_tails(rows,
                leagues=("england_premier_league",),
                history_start="2022-01-01",
                evaluation_start="2022-03-10",
                evaluation_end="2022-05-18")

    def test_no_manual_cohort_size_and_year_league_slices(self):
        base = synthetic(142)
        spanish = copy.deepcopy(base)
        for row in spanish:
            row["league"] = "spain_la_liga"
            row["source_match_id"] = str(int(row["source_match_id"]) + 20000)
        result = evaluate_archive_tails(
            base + spanish,
            leagues=("england_premier_league", "spain_la_liga"),
            history_start="2022-01-01",
            evaluation_start="2022-03-10",
            evaluation_end="2022-05-18")
        total = result["scored_distinct_fixture_count"]
        self.assertGreater(total, 60)
        self.assertEqual(total, sum(
            x["scenarios"]["independent_poisson_reference"]["matches"]
            for x in result["by_league"].values()))
        self.assertEqual(total,
                         result["by_calendar_year"]["2022"]["scenarios"]
                               ["independent_poisson_reference"]["matches"])
        self.assertFalse(result["fixed_match_batch_limit_used"])
        self.assertTrue(result["same_fixture_set_for_all_scenarios"])
        self.assertFalse(result["production_ready"])

    def test_archive_selection_errors_do_not_look_like_accuracy(self):
        x = synthetic(140)
        for kwargs in (
            {"leagues": ("england_premier_league", "england_premier_league")},
            {"leagues": ("foreign_league",)},
            {"history_start": "2022-03-11",
             "evaluation_start": "2022-03-10"},
            {"evaluation_start": "2022-01-03",
             "evaluation_end": "2022-01-04"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                evaluate_archive_tails(x, **kwargs)

    def test_offline_cli_reads_real_shaped_jsonl_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.jsonl"
            body = "".join(json.dumps(r) + "\n" for r in synthetic(143))
            source.write_text(body, encoding="utf-8")
            report = root / "result.json"
            args = ["--input", str(source), "--output", str(report),
                    "--league", "england_premier_league",
                    "--history-start", "2022-01-01",
                    "--evaluation-start", "2022-03-10",
                    "--evaluation-end", "2022-05-18"]
            self.assertEqual(main(args), 0)
            saved = json.loads(report.read_text(encoding="utf-8"))
            self.assertGreater(saved["scored_distinct_fixture_count"], 30)
            self.assertEqual(saved["original_archive_file_sha256"],
                             hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertEqual(main(args), 2)
            self.assertFalse(saved["production_ready"])

    def test_categories_and_ou_events_are_consistent(self):
        for actual in (0, 1, 2, 3, 4, 5, 8, 15):
            graded = grade_total(2.8, actual)
            for item in graded.values():
                events = item["events"]
                self.assertEqual(events["four_plus"]["actual"],
                                 events["over_3_5"]["actual"])
                self.assertEqual(events["six_plus"]["actual"],
                                 events["over_5_5"]["actual"])
                self.assertEqual(events["zero"]["actual"], int(actual == 0))
                self.assertGreaterEqual(item["category_brier"], 0)

if __name__ == "__main__":
    unittest.main()
