"""Current 2026-27 xG ingestion must fail closed, never fabricate coverage."""
import copy
import unittest
from scripts.current_season_xg_gate import audit_current_season


LEAGUES = {"EPL": "england_premier_league", "La_Liga": "spain_la_liga",
           "Bundesliga": "germany_bundesliga", "Serie_A": "italy_serie_a",
           "Ligue_1": "france_ligue_1"}


def records():
    rows, sources = [], []
    for i, (code, league) in enumerate(LEAGUES.items()):
        rows.append({"source_match_id": str(1000 + i), "season_start_year": 2026,
                     "league": league, "date": "2026-10-01", "home_team": "Home " + code,
                     "away_team": "Away " + code, "home_xg": 1.25, "away_xg": 0.82,
                     "fetched_at_utc": "2026-10-23T08:00:00+00:00",
                     "source_url": f"https://understat.com/league/{code}/2026"})
        sources.append({"league_code": code, "league": league, "season_start_year": 2026,
                        "url": f"https://understat.com/getLeagueData/{code}/2026",
                        "sha256": "a" * 64, "source_bytes": 500, "records_imported": 1,
                        "status": "imported"})
    return rows, sources


class CurrentXgGateTests(unittest.TestCase):
    def check(self, alter=lambda a, b: None, prior=0):
        rows, sources = records()
        alter(rows, sources)
        return audit_current_season(rows, sources, season=2026,
                                    leagues=LEAGUES, previous_archive_rows=prior)

    def test_nonempty_all_leagues_is_diagnostic_only(self):
        r = self.check()
        self.assertTrue(r["eligible"])
        self.assertFalse(r["historical_prematch_availability_verified"])
        self.assertFalse(r["source_body_bytes_retained_in_archive"])
        self.assertFalse(r["production_ready"])
        self.assertEqual(len(r["records_by_league"]), 5)

    def test_missing_current_season_league_blocks(self):
        self.assertFalse(self.check(lambda a, b: a.pop())["eligible"])

    def test_missing_current_season_provider_blocks(self):
        self.assertFalse(self.check(lambda a, b: b.pop())["eligible"])

    def test_no_complete_match_blocks(self):
        self.assertFalse(audit_current_season([], [], season=2026, leagues=LEAGUES)["eligible"])

    def test_mismatched_source_counts_block(self):
        self.assertFalse(self.check(lambda a, b: b[0].update(records_imported=2))["eligible"])

    def test_missing_source_hash_blocks(self):
        self.assertFalse(self.check(lambda a, b: b[0].update(sha256="fake"))["eligible"])

    def test_unverified_future_result_blocks(self):
        self.assertFalse(self.check(lambda a, b: a[0].update(date="2026-12-01"))["eligible"])

    def test_missing_capture_timestamp_blocks(self):
        self.assertFalse(self.check(lambda a, b: a[0].pop("fetched_at_utc"))["eligible"])

    def test_nonfinite_xg_blocks(self):
        self.assertFalse(self.check(lambda a, b: a[0].update(home_xg=float("nan")))["eligible"])

    def test_bool_xg_blocks(self):
        self.assertFalse(self.check(lambda a, b: a[0].update(away_xg=True))["eligible"])

    def test_duplicate_fixture_source_id_blocks(self):
        def mutate(rows, sources):
            duplicate = copy.deepcopy(rows[0])
            rows.append(duplicate)
            sources[0]["records_imported"] = 2
        self.assertFalse(self.check(mutate)["eligible"])

    def test_archive_cannot_shrink_or_stay_same(self):
        self.assertTrue(self.check(prior=5)["eligible"])
        self.assertTrue(self.check(prior=4)["eligible"])
        self.assertFalse(self.check(prior=6)["eligible"])

    def test_wrong_provider_url_blocks(self):
        self.assertFalse(self.check(lambda a, b: b[0].update(url="https://other.com/fake"))["eligible"])

    def test_wrong_league_code_blocks(self):
        self.assertFalse(self.check(lambda a, b: b[0].update(league_code="Bundesliga"))["eligible"])

    def test_prior_history_does_not_replace_missing_current_year(self):
        def mutate(rows, sources):
            for row in rows:
                row["season_start_year"] = 2025
        self.assertFalse(self.check(mutate)["eligible"])


if __name__ == "__main__":
    unittest.main()
