import unittest

from scripts.audit_xg_match_identity import triage_unmatched


def result(**changes):
    row = {
        "match_id": "results:123", "league": "france_ligue_1",
        "date": "2026-02-06", "home_team": "FC Metz", "away_team": "Lille OSC",
        "home_goals": 0, "away_goals": 0,
    }
    row.update(changes)
    return row


def xg(**changes):
    row = {
        "source_match_id": "understat:777", "league": "france_ligue_1",
        "date": "2026-02-07", "home_team": "Metz", "away_team": "Lille",
        "home_goals": 0, "away_goals": 0, "home_xg": 0.7, "away_xg": 1.4,
        "source_url": "https://understat.com/match/777",
    }
    row.update(changes)
    return row


class MatchIdentityTriageTests(unittest.TestCase):
    def test_score_matched_one_day_offset_not_automatically_joined(self):
        t = triage_unmatched([result()], [xg()])
        self.assertEqual(t["exact_fixture_matches"], 0)
        self.assertEqual(t["potential_score_crosschecked"], 1)
        self.assertEqual(t["review_items"][0]["status"], "STRONG_ONE_DAY_SCORE_MATCH_NOT_JOINED")
        self.assertFalse(t["review_items"][0]["model_join_allowed"])
        self.assertEqual(t["matches_auto_joined"], 0)
        self.assertFalse(t["production_ready"])

    def test_score_conflict_is_not_misreported_as_strong(self):
        t = triage_unmatched([result()], [xg(away_goals=3)])
        self.assertEqual(t["potential_score_crosschecked"], 0)
        self.assertEqual(t["review_items"][0]["status"], "REVIEW_AMBIGUOUS_OR_SCORE_CONFLICT")

    def test_postponed_or_resumed_match_requires_manual_review(self):
        t = triage_unmatched([result(date="2024-04-25", league="italy_serie_a",
                                     home_team="Udinese", away_team="Roma", home_goals=1, away_goals=2)],
                             [xg(date="2024-04-14", league="italy_serie_a",
                                 home_team="Udinese", away_team="Roma", home_goals=1, away_goals=2)])
        self.assertEqual(t["review_items"][0]["status"], "REVIEW_POSTPONED_OR_DATE_GAP")
        self.assertEqual(t["matches_auto_joined"], 0)

    def test_exact_matches_remain_exact(self):
        t = triage_unmatched([result(date="2026-02-07")], [xg()])
        self.assertEqual(t["exact_fixture_matches"], 1)
        self.assertEqual(t["unmatched_result_rows"], 0)
        self.assertEqual(t["review_items"], [])

    def test_two_source_fixtures_near_same_date_ambiguous(self):
        t = triage_unmatched([result()], [xg(), xg(source_match_id="understat:888",date="2026-02-08")])
        self.assertEqual(t["potential_score_crosschecked"], 0)
        self.assertEqual(t["review_items"][0]["status"], "REVIEW_AMBIGUOUS_OR_SCORE_CONFLICT")

    def test_duplicate_results_fail_closed(self):
        t = triage_unmatched([result(), result(match_id="other")], [xg()])
        self.assertEqual(t["status"], "BLOCKED_DUPLICATE_FIXTURES")

    def test_duplicate_xg_fixture_keys_fail_closed(self):
        t = triage_unmatched([result()], [xg(), xg(source_match_id="other")])
        self.assertEqual(t["status"], "BLOCKED_DUPLICATE_FIXTURES")

    def test_bad_xg_metadata_never_qualifies_as_strong(self):
        for delta in ({"source_match_id": ""}, {"home_xg": float("nan")},
                      {"source_url": "http://unverified.example/match/777"}):
            with self.subTest(delta=delta):
                t = triage_unmatched([result()], [xg(**delta)])
                self.assertEqual(t["potential_score_crosschecked"], 0)

    def test_seasonal_repeats_do_not_create_false_ambiguity(self):
        r = [result(), result(match_id="prior-year", date="2025-02-06")]
        source = [xg(), xg(source_match_id="prior", date="2025-02-07")]
        t = triage_unmatched(r, source)
        self.assertEqual(t["potential_score_crosschecked"], 2)

    def test_nearby_duplicate_results_are_not_assigned(self):
        r = [result(), result(match_id="replayed",date="2026-02-05")]
        t = triage_unmatched(r, [xg()])
        self.assertEqual(t["potential_score_crosschecked"], 0)

    def test_unresolved_identity_retained_and_not_joined(self):
        t = triage_unmatched([result()], [xg(home_team="Other")])
        self.assertEqual(t["review_items"][0]["status"], "UNRESOLVED_NO_NEARBY_SOURCE_MATCH")
        self.assertEqual(t["matches_auto_joined"], 0)

    def test_invalid_window_is_rejected(self):
        with self.assertRaises(ValueError):
            triage_unmatched([result()], [xg()], max_calendar_days=0)


if __name__ == "__main__":
    unittest.main()
