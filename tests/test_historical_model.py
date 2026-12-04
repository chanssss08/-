import copy
import unittest

from historical_model import forecast_history


TARGET = {"match_id": "target", "competition": "League", "home_team": "Home", "away_team": "Away",
          "kickoff_utc": "2026-10-24T14:00:00Z"}
ASOF = "2026-10-21T10:00:00Z"
CONFIG = {"min_league_history": 4, "min_team_history": 2, "window": 3, "shrinkage": 2.0}


def history():
    rows = []
    for i, (h, a) in enumerate([("Home", "Other1"), ("Other2", "Away"), ("Home", "Other2"), ("Other1", "Away")]):
        rows.append({"match_id": f"m{i}", "competition": "League", "date": f"2026-10-{10+i:02}",
                     "home_team": h, "away_team": a, "home_xg": 2.0, "away_xg": 1.0, "completed": True,
                     "available_at_utc": "2026-10-20T10:00:00Z", "source_url": "https://example.org/history",
                     "source_body_sha256": "a" * 64})
    return rows


class HistoricalModelTests(unittest.TestCase):
    def predict(self, rows=None, **kwargs):
        return forecast_history(TARGET, history() if rows is None else rows,
                                analysis_at_utc=ASOF, config=kwargs.get("config", CONFIG))

    def test_neutral_venue_rates_reproduce_league_means(self):
        result = self.predict()
        self.assertEqual(result["status"], "RESEARCH_FORECAST")
        self.assertEqual(result["goal_forecast"]["home"], 2)
        self.assertEqual(result["goal_forecast"]["away"], 1)
        self.assertAlmostEqual(sum(result["probabilities"].values()), 1, places=5)
        self.assertFalse(result["market_inputs_used"])
        self.assertFalse(result["production_ready"])
        self.assertEqual(result["history_latest_dates"]["away"], "2026-10-13")
        self.assertEqual(result["team_history_age_days_at_cutoff"]["away"], 8)

    def test_team_attack_change_changes_forecast_without_odds(self):
        rows = history()
        rows[0]["home_xg"] = rows[2]["home_xg"] = 3
        self.assertGreater(self.predict(rows)["goal_forecast"]["home"], self.predict()["goal_forecast"]["home"])

    def test_unavailable_measurements_do_not_change_forecast(self):
        rows = history()
        rows.append({**rows[0], "match_id": "unavailable", "date": "2026-10-15", "home_xg": 20,
                     "available_at_utc": "2026-10-22T10:00:00Z"})
        result = self.predict(rows)
        self.assertEqual(result["probabilities"], self.predict()["probabilities"])
        self.assertEqual(result["input_snapshot_sha256"], self.predict()["input_snapshot_sha256"])
        self.assertEqual(result["excluded"]["not_available_at_cutoff"], 1)

    def test_target_day_results_are_excluded(self):
        rows = history()
        rows.append({**rows[0], "match_id": "later", "date": "2026-10-24", "available_at_utc": "2026-10-24T20:00:00Z"})
        self.assertEqual(self.predict(rows)["probabilities"], self.predict()["probabilities"])

    def test_duplicate_identity_and_missing_availability_block(self):
        for rows in (history() + [history()[0]], [{k: v for k, v in x.items() if k != "available_at_utc"} for x in history()]):
            with self.subTest(rows=len(rows)):
                self.assertEqual(self.predict(rows)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_same_name_in_other_league_cannot_fill_team_samples(self):
        rows = history()
        rows[0]["competition"] = "Other League"
        self.assertIsNone(self.predict(rows)["probabilities"])

    def test_snapshot_is_order_invariant_and_input_is_not_mutated(self):
        rows = history()
        before = copy.deepcopy(rows)
        result = self.predict(rows)
        self.assertEqual(result["input_snapshot_sha256"], self.predict(list(reversed(rows)))["input_snapshot_sha256"])
        self.assertEqual(rows, before)

    def test_no_backdated_target_or_outcomes(self):
        for change in ({"actual": "H"}, {"home_xg": 2}, {"kickoff_utc": ASOF}):
            result = forecast_history({**TARGET, **change}, history(), analysis_at_utc=ASOF, config=CONFIG)
            self.assertIsNone(result["probabilities"])

    def test_insufficient_samples_and_invalid_numbers_are_explicit(self):
        self.assertEqual(self.predict(history()[:2])["issues"], ["insufficient_prior_history"])
        for value in (True, float("nan"), 21, -1):
            rows = history()
            rows[0]["home_xg"] = value
            self.assertEqual(self.predict(rows)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_target_id_cannot_be_reused_with_earlier_date(self):
        rows = history()
        rows[0]["match_id"] = "target"
        self.assertIsNone(self.predict(rows)["probabilities"])

    def test_huge_config_and_unchecked_extra_fields(self):
        self.assertIsNone(self.predict(config={**CONFIG, "shrinkage": 10 ** 1000})["probabilities"])
        rows = history()
        rows[0]["unrelated"] = float("nan")
        self.assertEqual(self.predict(rows)["probabilities"], self.predict()["probabilities"])


if __name__ == "__main__":
    unittest.main()
