import copy
import json
import unittest
from unittest.mock import patch

import engine
from prematch_contract import validate_prematch
from prematch_fixtures import AS_OF, POLICY, complete, rehash


class PrematchEngineTests(unittest.TestCase):
    def gate(self, row, **changes):
        return validate_prematch(row, analysis_at_utc=changes.get("as_of", AS_OF), market_policy=changes.get("policy", POLICY))

    def test_default_public_entry_blocks_before_any_calculation(self):
        with patch("engine._analyze") as calculation:
            result = engine.analyze({"odds_1x2": {"H": 2.1, "D": 3.2, "A": 3.6}})
            calculation.assert_not_called()
        self.assertEqual(result["status"], "BLOCKED_PREMATCH_INPUTS")
        self.assertIsNone(result["probabilities"])

    def test_complete_record_uses_actual_core_and_stays_nonproduction(self):
        result = engine.analyze(complete(), analysis_at_utc=AS_OF, market_policy=POLICY)
        self.assertEqual(result["status"], "ANALYZED", result.get("input_gate"))
        self.assertTrue(result["model_eligible"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["input_gate"]["external_provenance_authenticated"])
        self.assertFalse(result["input_quality"]["evidence"]["verified_explicit_xg"])
        self.assertAlmostEqual(sum(result["probabilities"].values()), 1, places=3)

    def test_predict_facade_requires_explicit_envelope(self):
        result = engine.MODEL.predict({"match": complete(), "analysis_at_utc": AS_OF, "market_policy": POLICY})
        self.assertTrue(result["model_eligible"])
        self.assertFalse(engine.MODEL.predict(complete())["model_eligible"])

    def test_explicit_diagnostic_entry_remains_available(self):
        result = engine.analyze_diagnostic({"odds_1x2": {"H": 2.1, "D": 3.2, "A": 3.6}})
        self.assertEqual(result["analysis_mode"], "DIAGNOSTIC_ONLY")
        self.assertFalse(result["model_eligible"])

    def test_missing_or_naive_cutoff_does_not_open_gate(self):
        for value in (None, "bad", "2026-10-19T11:00:00"):
            self.assertFalse(self.gate(complete(), as_of=value)["model_eligible"])

    def test_at_or_after_kickoff_analysis_blocked(self):
        for value in ("2026-10-19T12:00:00Z", "2026-10-19T12:00:01Z"):
            self.assertFalse(self.gate(complete(), as_of=value)["model_eligible"])

    def test_kickoff_and_fixture_date_alias_conflicts_blocked(self):
        for changes in ({"kickoff": "2026-10-19T13:00:00Z"}, {"fixture_date": "2026-10-20"}):
            row = complete(); row.update(changes)
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_target_outcomes_forbidden_even_when_core_is_complete(self):
        for key in ("actual", "result", "home_goals", "away_goals", "score"):
            row = complete(); row[key] = None
            self.assertIn("target_outcome_fields_forbidden", self.gate(row)["issues"])

    def test_all_core_fields_require_value_bound_evidence(self):
        for field in list(complete()["evidence"]):
            row = complete(); del row["evidence"][field]
            self.assertFalse(self.gate(row)["model_eligible"], field)

    def test_modified_xg_does_not_match_original_evidence(self):
        row = complete(); row["xg_home"] = 1.8
        self.assertIn("field_value_hash_mismatch:xg", self.gate(row)["issues"])

    def test_outcome_xg_cannot_be_relabelled_by_a_valid_number(self):
        row = complete(); row["evidence"]["xg"]["kind"] = "target_match_observed"
        self.assertIn("xg_requires_prematch_forecast_semantics", self.gate(row)["issues"])

    def test_forecast_xg_domain_matches_core(self):
        for value in (True, -1, 8.1, float("nan"), 10 ** 1000):
            row = complete(); row["xg_home"] = value
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_missing_or_duplicate_lineup_players_blocked(self):
        for players in (["one"] * 11, [""] * 11, ["one"]):
            row = complete(); row["lineups"]["home_xi"] = players; rehash(row)
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_one_player_cannot_appear_for_both_sides(self):
        row = complete(); row["lineups"]["away_xi"][0] = row["lineups"]["home_xi"][0]; rehash(row)
        self.assertIn("player_cannot_be_in_both_xis", self.gate(row)["issues"])

    def test_lineup_needs_declared_official_source(self):
        for value in ("provider", [], None):
            row = complete(); row["sources"][0]["source_type"] = value
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_empty_injury_lists_are_explicit_reports_not_missing_fields(self):
        self.assertTrue(self.gate(complete())["model_eligible"])
        row = complete(); del row["injuries"]["away"]; rehash(row)
        self.assertFalse(self.gate(row)["model_eligible"])

    def test_nonprior_or_malformed_history_is_blocked(self):
        for changes in ({"date": "2026-10-19"}, {"date": "2026-10-20"}, {"date": "2026-02-30"},
                        {"league": "Other"}, {"home_goals": True}):
            row = complete(); row["historical_matches"][0].update(changes); rehash(row)
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_duplicate_history_is_blocked(self):
        row = complete(); row["historical_matches"] *= 2; rehash(row)
        self.assertFalse(self.gate(row)["model_eligible"])

    def test_source_and_evidence_time_order_is_checked(self):
        for observed, retrieved in (("2026-10-19T10:57:00Z", "2026-10-19T10:56:00Z"),
                                    ("2026-10-19T10:55:00Z", "2026-10-19T11:01:00Z"),
                                    ("bad", "2026-10-19T10:56:00Z")):
            row = complete(); row["evidence"]["xg"].update(observed_at_utc=observed, retrieved_at_utc=retrieved)
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_stale_feature_evidence_blocked(self):
        row = complete(); row["evidence"]["xg"]["observed_at_utc"] = "2026-10-19T09:00:00Z"
        self.assertIn("stale_field_evidence:xg", self.gate(row)["issues"])

    def test_late_source_and_duplicate_source_ids_blocked(self):
        row = complete(); row["sources"][1]["retrieved_at_utc"] = "2026-10-19T11:01:00Z"
        self.assertFalse(self.gate(row)["model_eligible"])
        row = complete(); row["sources"].append(copy.deepcopy(row["sources"][0]))
        self.assertIn("duplicate_source_id", self.gate(row)["issues"])

    def test_provider_renaming_cannot_replace_independence_groups(self):
        for key in ("provider_id", "independence_group"):
            row = complete()
            for source in row["sources"]: source[key] = "same"
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_unrelated_unused_provider_does_not_add_used_independence(self):
        row = complete()
        for source in row["sources"]: source["provider_id"] = source["independence_group"] = "same"
        extra = copy.deepcopy(row["sources"][0]); extra.update(source_id="unused", provider_id="extra", independence_group="extra")
        row["sources"].append(extra)
        self.assertFalse(self.gate(row)["model_eligible"])

    def test_three_market_quote_sets_are_required(self):
        for market in ("1x2", "asian_handicap", "totals"):
            row = complete(); del row["market_quotes"][market]; rehash(row)
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_different_lines_do_not_satisfy_same_line_company_requirement(self):
        for market, line in (("asian_handicap", -.5), ("totals", 2.75)):
            row = complete(); row["market_quotes"][market][1]["line"] = line; rehash(row)
            self.assertFalse(self.gate(row)["model_eligible"])

    def test_reference_prices_must_match_actual_selected_snapshot(self):
        row = complete(); row["odds_1x2"]["H"] = 2.3; rehash(row)
        self.assertIn("core_1x2_must_match_reference_snapshot", self.gate(row)["issues"])

    def test_reference_evidence_timestamp_cannot_differ_from_quote(self):
        row = complete(); row["evidence"]["odds_1x2"]["observed_at_utc"] = "2026-10-19T10:54:00Z"
        self.assertIn("reference_evidence_binding_mismatch:odds_1x2", self.gate(row)["issues"])

    def test_selected_quote_must_have_registered_source(self):
        row = complete(); row["market_quotes"]["1x2"][1]["source_url"] = "https://other.example/quotes"; rehash(row)
        self.assertIn("selected_quote_source_unbound:1x2", self.gate(row)["issues"])

    def test_stale_quotes_and_unknown_reference_cannot_open_gate(self):
        row = complete(); row["market_quotes"]["1x2"][0]["observed_at_utc"] = "2026-10-19T09:00:00Z"; rehash(row)
        self.assertFalse(self.gate(row)["model_eligible"])
        self.assertFalse(self.gate(complete(), policy={**POLICY, "reference_bookmaker_id": "unknown"})["model_eligible"])

    def test_market_format_and_direction_must_be_explicit(self):
        for path, value in (("odds_format", "hong_kong"), ("market_period", "first_half")):
            row = complete(); row[path] = value
            self.assertFalse(self.gate(row)["model_eligible"])
        row = complete(); row["asian_handicap"]["line_basis"] = "away"; rehash(row)
        self.assertFalse(self.gate(row)["model_eligible"])

    def test_field_hash_and_quote_policy_cannot_be_omitted(self):
        row = complete(); row["evidence"]["xg"]["value_sha256"] = "0" * 64
        self.assertFalse(self.gate(row)["model_eligible"])
        self.assertFalse(self.gate(complete(), policy={})["model_eligible"])

    def test_invalid_payloads_return_blocked_json_without_crashing(self):
        for value in (None, [], True, {}, {"sources": [[], {}]}):
            result = engine.analyze(value, analysis_at_utc=AS_OF, market_policy=POLICY)
            self.assertFalse(result["model_eligible"])
            json.dumps(result, allow_nan=False)

    def test_unvalidated_optional_features_do_not_reach_core(self):
        row = complete(); row["team_rates"] = {"unsafe": True}
        actual_core = engine._analyze
        with patch("engine._analyze", wraps=actual_core) as core:
            result = engine.analyze(row, analysis_at_utc=AS_OF, market_policy=POLICY)
            self.assertNotIn("team_rates", core.call_args.args[0])
        self.assertTrue(result["model_eligible"])

    def test_input_is_not_mutated(self):
        row = complete(); before = copy.deepcopy(row)
        engine.analyze(row, analysis_at_utc=AS_OF, market_policy=POLICY)
        self.assertEqual(row, before)

    def test_mixed_invalid_totals_keys_and_shapes_cannot_crash_gate(self):
        row = complete()
        row["totals"] = {2.5: None, "2.5": {"over": 1.9, "under": 1.95}}
        result = engine.analyze(row, analysis_at_utc=AS_OF, market_policy=POLICY)
        self.assertFalse(result["model_eligible"])
        json.dumps(result, allow_nan=False)

    def test_quote_batch_evidence_cannot_precede_its_contents(self):
        row = complete(); row["evidence"]["market_quotes"]["observed_at_utc"] = "2026-10-19T10:54:00Z"
        self.assertFalse(self.gate(row)["model_eligible"])

    def test_handicap_and_totals_core_prices_must_match_reference(self):
        row = complete(); row["asian_handicap"]["home"] = 2.1; rehash(row)
        self.assertIn("core_handicap_must_match_reference_snapshot", self.gate(row)["issues"])
        row = complete(); row["totals"]["2.5"]["over"] = 2.1; rehash(row)
        self.assertIn("core_totals_must_match_reference_snapshot", self.gate(row)["issues"])

    def test_each_core_totals_line_needs_its_own_qualified_group(self):
        row = complete(); row["totals"]["2.75"] = {"over": 1.9, "under": 1.95}
        added = copy.deepcopy(row["market_quotes"]["totals"][0]); added["line"] = 2.75
        row["market_quotes"]["totals"].append(added); rehash(row)
        self.assertFalse(self.gate(row)["model_eligible"])
        added_b = copy.deepcopy(added); added_b["bookmaker_id"] = "synthetic-b"
        row["market_quotes"]["totals"].append(added_b); rehash(row)
        self.assertTrue(self.gate(row)["model_eligible"])

    def test_invalid_core_result_cannot_be_returned_as_eligible(self):
        for output in (None, {"status": "INSUFFICIENT_DATA"},
                       {"status": "ANALYZED", "probabilities": {"H": .9, "D": .9, "A": .1}},
                       {"status": "ANALYZED", "probabilities": {"H": float("nan"), "D": .2, "A": .3}}):
            with patch("engine._analyze", return_value=output):
                result = engine.analyze(complete(), analysis_at_utc=AS_OF, market_policy=POLICY)
            self.assertEqual(result["status"], "BLOCKED_ENGINE_RESULT")
            self.assertIsNone(result["probabilities"])


if __name__ == "__main__":
    unittest.main()
