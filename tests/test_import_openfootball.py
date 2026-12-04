import unittest

from scripts.import_openfootball import normalize_source_date, normalize_team_for_score_join, score_pair


class SecondaryScoreJoinNormalizationTests(unittest.TestCase):
    def test_normalizes_common_cross_source_team_labels(self):
        self.assertEqual(normalize_team_for_score_join("AFC Bournemouth"), "bournemouth")
        self.assertEqual(normalize_team_for_score_join("Man City"), "manchester city")
        self.assertEqual(normalize_team_for_score_join("Paris SG"), "paris saint germain")
        self.assertEqual(normalize_team_for_score_join("Atalanta BC"), "atalanta")
        self.assertEqual(normalize_team_for_score_join("Como 1907"), "como")
        self.assertEqual(normalize_team_for_score_join("RCD Espanyol de Barcelona"), "espanyol")
        self.assertEqual(normalize_team_for_score_join("Olympique Marseille"), "marseille")
        self.assertEqual(normalize_team_for_score_join("EA Guingamp"), "guingamp")
        self.assertEqual(normalize_team_for_score_join("Bor. Mönchengladbach"), "borussia monchengladbach")
        self.assertEqual(normalize_team_for_score_join("Hannover 96"), "hannover")

class SourceScoreParsingTests(unittest.TestCase):
    def test_accepts_object_full_time_score(self):
        self.assertEqual(score_pair({"score": {"ft": [2, 1]}}), (2, 1))

    def test_accepts_direct_score_pair(self):
        self.assertEqual(score_pair({"score": [0, 0]}), (0, 0))

    def test_rejects_invalid_score_pair(self):
        self.assertIsNone(score_pair({"score": [1]}))
        self.assertIsNone(score_pair({"score": [1, -1]}))
        self.assertIsNone(score_pair({"score": [True, 0]}))
        self.assertIsNone(score_pair({"score": {"ht": [1, 0]}}))


class SourceDateNormalizationTests(unittest.TestCase):
    def test_corrects_july_2019_dates_in_resumed_premier_league_season(self):
        self.assertEqual(
            normalize_source_date("2019-20", "england_premier_league", "2019-07-01"),
            "2020-07-01",
        )
        self.assertEqual(
            normalize_source_date("2019-20", "england_premier_league", "2019-07-26"),
            "2020-07-26",
        )

    def test_does_not_change_dates_for_other_leagues_or_seasons(self):
        self.assertEqual(
            normalize_source_date("2019-20", "italy_serie_a", "2019-07-01"),
            "2019-07-01",
        )
        self.assertEqual(
            normalize_source_date("2020-21", "england_premier_league", "2020-07-01"),
            "2020-07-01",
        )
        self.assertEqual(
            normalize_source_date("2019-20", "england_premier_league", "2020-06-30"),
            "2020-06-30",
        )

    def test_leaves_normal_season_dates_unchanged(self):
        self.assertEqual(
            normalize_source_date("2019-20", "england_premier_league", "2019-08-09"),
            "2019-08-09",
        )

    def test_corrected_july_dates_fall_in_the_following_calendar_year(self):
        for day in ("01", "02", "13", "26"):
            self.assertEqual(
                normalize_source_date("2019-20", "england_premier_league", f"2019-07-{day}"),
                f"2020-07-{day}",
            )

    def test_june_30_2020_is_a_valid_resumption_date_and_is_preserved(self):
        self.assertEqual(
            normalize_source_date("2019-20", "england_premier_league", "2020-06-30"),
            "2020-06-30",
        )


if __name__ == "__main__":
    unittest.main()
