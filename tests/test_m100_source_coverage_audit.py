"""M100 exact-fixture source-coverage tests: no invented results or market clocks."""
import copy
import hashlib
import json
import unittest

from scripts.m100_source_coverage_audit import audit

ASOF = "2026-11-04T07:00:00Z"

def fixture(mid, kickoff, hid, aid):
    return {
        "match_id": mid, "kickoff_utc": kickoff,
        "home_team": {"id": hid, "name": "Home"},
        "away_team": {"id": aid, "name": "Away"},
        "production_ready": False,
    }

def dumped(obj):
    return (json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n").encode()

def sample():
    f = {"collection_started_utc": "2026-11-04T06:00:00Z",
         "scheduled_fixtures_observed": 2, "production_ready": False,
         "fixtures": [
             fixture("espn:eng.1:1", "2026-11-06T19:00:00Z", "100", "200"),
             fixture("espn:fra.1:2", "2026-11-07T20:00:00Z", "300", "400")]}
    digest = hashlib.sha256(dumped(f)).hexdigest()
    frozen = {
        "source_index_collection_started_utc": f["collection_started_utc"],
        "planned_fixtures_observed": 2, "frozen_research_forecasts": 1,
        "not_frozen_count": 1,
        "reason_counts": {
            "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY": 1,
            "LEAGUE_NOT_COVERED_BY_XG_ARCHIVE": 1},
        "fixture_index_sha256": digest, "production_ready": False,
        "fixtures": [
            {"match_id": "espn:eng.1:1", "espn_kickoff_utc": "2026-11-06T19:00:00Z",
             "status": "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY",
             "direction": "NO_CALL", "production_ready": False,
             "real_forecast_frozen": True, "reason": None},
            {"match_id": "espn:fra.1:2", "espn_kickoff_utc": "2026-11-07T20:00:00Z",
             "status": "NOT_FROZEN", "direction": "NO_CALL",
             "reason": "LEAGUE_NOT_COVERED_BY_XG_ARCHIVE",
             "production_ready": False}]}
    market = {
        "current_forward_index_sha256": digest,
        "status": "CAPTURED_MARKET_OBSERVATIONS_UNAUTHENTICATED",
        "true_opening_latest_quote_verified": False,
        "independent_bookmaker_consensus_verified": False,
        "production_ready": False,
        "observations": [], "observations_total": 4}
    for typ in ("moneyline", "pointSpread", "total"):
        market["observations"].append({
            "fixture_id": "espn:eng.1:1", "kickoff_utc": "2026-11-06T19:00:00Z",
            "home_team_id": "100", "away_team_id": "200",
            "market_type": typ, "capture_retrieved_at_utc": "2026-11-04T06:01:00Z"})
    market["observations"].append({
        "fixture_id": "espn:fra.1:2", "kickoff_utc": "2026-11-07T20:00:00Z",
        "home_team_id": "300", "away_team_id": "400",
        "market_type": "moneyline",
        "capture_retrieved_at_utc": "2026-11-04T06:01:00Z"})
    injury = {
        "forward_fixture_index_sha256": digest,
        "status": "INJURY_SOURCE_RAW_CAPTURED_NOT_VALIDATED",
        "lineups_requested_or_required": False,
        "roster_player_id_binding_verified": False,
        "captured_raw_responses": 2,
        "payload_state_counts": {"EMPTY_RESPONSE": 2},
        "verified_injury_records_for_model": 0,
        "production_ready": False}
    raw = {
        "source_index_sha256": digest,
        "status": "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED",
        "byte_bound_fixtures": 2,
        "fixture_count": 2, "issues": [], "production_ready": False}
    return [f, frozen, market, injury, raw]

def check(docs, when=ASOF):
    return audit(*(dumped(x) for x in docs), as_of_utc=when)


class SourceCoverageTests(unittest.TestCase):
    def test_frozen_market_and_future_are_same_batch_only(self):
        result = check(sample())
        self.assertEqual(result["status"], "RESEARCH_SOURCE_COVERAGE_DESCRIPTIVE_ONLY")
        self.assertEqual(result["blockers"], [])
        self.assertEqual(result["fixture_count"], 2)
        self.assertEqual(result["future_kickoffs_remaining"], 2)
        self.assertEqual(result["research_frozen"], 1)
        self.assertEqual(result["research_unfrozen"], 1)
        self.assertEqual(result["market_observations_matching_batch"], 4)
        self.assertEqual(result["pre_kickoff_market_fixture_coverage"],
                         {"moneyline": 2, "pointSpread": 1, "total": 1})
        self.assertEqual(result["all_three_market_fixture_count"], 1)
        self.assertEqual(result["by_league"]["eng.1"]["research_frozen"], 1)
        self.assertFalse(result["historical_opening_closing_odds_verified"])
        self.assertFalse(result["prediction_accuracy_updated"])
        self.assertFalse(result["production_ready"])

    def test_digests_across_all_5_files_must_match_raw_fixture_bytes(self):
        original = sample()
        for index in (1, 2, 3, 4):
            with self.subTest(index=index):
                changed = copy.deepcopy(original)
                field = ("fixture_index_sha256" if index == 1 else
                         "current_forward_index_sha256" if index == 2 else
                         "forward_fixture_index_sha256" if index == 3 else
                         "source_index_sha256")
                changed[index][field] = "f" * 64
                result = check(changed)
                self.assertEqual(result["status"], "SOURCE_COVERAGE_STRUCTURE_BLOCKED")
                self.assertIn("source_fixture_index_digest_mismatch", result["blockers"])

    def test_late_quote_is_rejected_not_counted_as_an_opening_quote(self):
        docs = sample()
        docs[2]["observations"][0]["capture_retrieved_at_utc"] = "2026-11-07T09:00:00Z"
        result = check(docs)
        self.assertIn("post_kickoff_market_captures_must_not_be_counted",
                      result["blockers"])
        self.assertEqual(result["pre_kickoff_market_fixture_coverage"]["moneyline"], 1)

    def test_unrelated_historical_ledger_rows_not_in_denominator(self):
        docs = sample()
        docs[2]["observations_total"] += 1
        docs[2]["observations"].append({
            "fixture_id": "espn:ita.1:999", "kickoff_utc": "2026-11-01T10:00:00Z",
            "home_team_id": "u", "away_team_id": "v",
            "market_type": "moneyline", "capture_retrieved_at_utc": "2026-11-01T01:00:00Z"})
        result = check(docs)
        self.assertEqual(result["status"], "RESEARCH_SOURCE_COVERAGE_DESCRIPTIVE_ONLY")
        self.assertEqual(result["market_observations_matching_batch"], 4)

    def test_duplicate_source_id_and_mismatched_frozen_kickoff_block(self):
        docs = sample()
        docs[0]["fixtures"][1]["match_id"] = docs[0]["fixtures"][0]["match_id"]
        self.assertIn("duplicate_fixture_id", check(docs)["blockers"])
        docs = sample()
        docs[1]["fixtures"][0]["espn_kickoff_utc"] = "2026-11-09T12:00:00Z"
        self.assertIn("frozen_kickoff_differs_from_source", check(docs)["blockers"])

    def test_stale_or_invented_freeze_reasons_are_blocked(self):
        docs = sample()
        docs[1]["reason_counts"]["LEAGUE_NOT_COVERED_BY_XG_ARCHIVE"] = 3
        self.assertIn("frozen_reason_breakdown_disagrees_with_per_fixture_sources",
                      check(docs)["blockers"])
        docs = sample()
        docs[1]["fixtures"][1]["reason"] = None
        self.assertIn("unfrozen_fixture_requires_explicit_reason",
                      check(docs)["blockers"])
        docs = sample()
        docs[2]["observations_total"] = 999
        self.assertIn("market_ledger_observation_count_mismatch",
                      check(docs)["blockers"])
        docs = sample()
        docs[3]["payload_state_counts"]["EMPTY_RESPONSE"] = 1
        self.assertIn("injury_raw_payload_states_do_not_match_capture_count",
                      check(docs)["blockers"])

    def test_no_lineups_or_false_authenticated_market_state(self):
        docs = sample()
        docs[3]["lineups_requested_or_required"] = True
        self.assertIn("injury_ledger_unexpected_validated_or_lineup_requirement",
                      check(docs)["blockers"])
        docs = sample()
        docs[2]["true_opening_latest_quote_verified"] = True
        self.assertIn("market_ledger_claims_unexpected_authenticated_state",
                      check(docs)["blockers"])

    def test_past_at_asof_does_not_relabel_sample_as_live_predictions(self):
        r = check(sample(), "2026-11-08T23:00:00Z")
        self.assertEqual(r["future_kickoffs_remaining"], 0)
        self.assertEqual(r["research_frozen"], 1)
        self.assertFalse(r["prediction_accuracy_updated"])
        self.assertFalse(r["full_research_cohort_scored_or_validated"])

    def test_invalid_times_and_malformed_json_rejected(self):
        with self.assertRaisesRegex(ValueError, "as_of_utc"):
            check(sample(), "2026-11-04T07:00:00")
        with self.assertRaisesRegex(ValueError, "invalid_frozen_JSON"):
            good = sample()
            audit(dumped(good[0]), b"{", *(dumped(x) for x in good[2:]),
                  as_of_utc=ASOF)


if __name__ == "__main__":
    unittest.main()
