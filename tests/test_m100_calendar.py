import copy
import unittest
from datetime import date, timedelta

from scripts.evaluate_m100_calendar import evaluate


def sample():
    rows, outcomes = [], []
    for i in range(80):
        day = (date(2025, 1, 1) + timedelta(days=i)).isoformat()
        h, a = ("Home", "Other") if i % 2 == 0 else ("Other", "Away")
        base = {"match_id": f"m{i:03}", "competition": "League", "date": day, "home_team": h, "away_team": a}
        rows.append({**base, "completed": True, "home_xg": 1.5, "away_xg": 1.0,
                     "available_at_utc": "2026-10-21T10:00:00Z", "source_url": "https://example.org/data",
                     "source_body_sha256": "a" * 64})
        outcomes.append({**base, "home_goals": 2 if i % 3 else 0, "away_goals": 1})
    return rows, outcomes


class M100CalendarTests(unittest.TestCase):
    def test_prior_date_only_and_current_receipts_are_preserved(self):
        rows, outcomes = sample()
        before = copy.deepcopy(rows)
        report = evaluate(rows, outcomes)
        self.assertEqual(report["evaluated_matches"], 30)
        self.assertFalse(report["historical_availability_verified"])
        self.assertFalse(report["untouched_holdout"])
        self.assertEqual(rows, before)
        self.assertTrue(all(c["max_predictor_date"] < c["date"] for c in report["cases"]))

    def test_target_measured_xg_does_not_change_its_prediction(self):
        rows, outcomes = sample()
        first = evaluate(rows, outcomes)["cases"][0]
        next(r for r in rows if r["match_id"] == first["match_id"])["home_xg"] = 20
        replay = evaluate(rows, outcomes)["cases"][0]
        self.assertEqual(first["model"], replay["model"])

    def test_target_day_other_fixture_never_changes_prediction(self):
        rows, outcomes = sample()
        baseline = evaluate(rows, outcomes)["cases"][0]
        rows.append({**rows[50], "match_id": "same-day-extra", "home_team": "New", "away_team": "Other", "home_xg": 20})
        outcomes.append({**outcomes[50], "match_id": "same-day-extra", "home_team": "New", "away_team": "Other", "home_goals": 20})
        replay = next(c for c in evaluate(rows, outcomes)["cases"] if c["match_id"] == baseline["match_id"])
        self.assertEqual(baseline["model"], replay["model"])
        self.assertEqual(baseline["league_frequency_baseline"], replay["league_frequency_baseline"])

    def test_market_comparison_uses_identical_intersection(self):
        rows, outcomes = sample()
        q = {**outcomes[50], "league": "League", "odds_1x2": {"home": 2, "draw": 3, "away": 4}}
        report = evaluate(rows, outcomes, [q])
        pair = report["market_same_fixture_comparison"]
        self.assertEqual(pair["matches"], 1)
        self.assertEqual(pair["model"]["matches"], pair["market"]["matches"])
        self.assertFalse(pair["prematch_odds_timestamps_verified"])
        q["home_goals"] += 1
        self.assertEqual(evaluate(rows, outcomes, [q])["market_same_fixture_comparison"]["matches"], 0)

    def test_duplicate_or_conflicting_results_are_rejected(self):
        rows, outcomes = sample()
        with self.assertRaises(ValueError):
            evaluate(rows + [rows[0]], outcomes)
        with self.assertRaises(ValueError):
            evaluate(rows, outcomes + [outcomes[0]])
        outcomes[0]["home_team"] = "Wrong"
        with self.assertRaises(ValueError):
            evaluate(rows, outcomes)

    def test_input_order_does_not_change_cohort_or_scores(self):
        rows, outcomes = sample()
        first = evaluate(rows, outcomes)
        second = evaluate(list(reversed(rows)), list(reversed(outcomes)))
        self.assertEqual(first["cases"], second["cases"])
        self.assertEqual(first["model"], second["model"])
