"""Repeated 23-match freezes must never be misreported as 46 independent cases."""
import copy
import math
import unittest

from scripts.m100_unique_forward_cohort import evaluate_unique_forward_cohort

RID1 = "39982369730"
RID2 = "39984852749"
FIRST = "espn:eng.1:401879256"
SECOND = "espn:ger.1:401884761"


def reg(*, reverse=False, ids=None):
    ids = [FIRST, SECOND] if ids is None else ids
    runs = [
        {"run_id": RID1, "index_sha256": "a"*64,
         "analysis_run_started_at_utc": "2026-10-23T15:55:24Z",
         "frozen_match_ids": ids[:],
         "frozen_match_count": len(ids), "production_ready": False},
        {"run_id": RID2, "index_sha256": "b"*64,
         "analysis_run_started_at_utc": "2026-10-23T16:12:56Z",
         "frozen_match_ids": ids[:],
         "frozen_match_count": len(ids), "production_ready": False},
    ]
    return {"schema_version": 1, "status": "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY",
            "runs": runs[::-1] if reverse else runs, "production_ready": False}


def done(mid, goals=(2, 1), probabilities=None):
    probs = probabilities or {"H": 0.5, "D": 0.3, "A": 0.2}
    actual = "H" if goals[0] > goals[1] else "A" if goals[0] < goals[1] else "D"
    winner = max(("H", "D", "A"), key=lambda k: probs[k]) == actual
    return {
        "match_id": mid,
        "status": "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY",
        "official_release_gate_scored": False,
        "original_json_m100_release_gate_binding": False,
        "source_identity_authenticated": False, "source_clock_authenticated": False,
        "production_ready": False,
        "raw_espn_body_sha256": "1"*64,
        "raw_capture_receipt_sha256": "2"*64,
        "frozen_manifest_sha256": "3"*64,
        "score": {"actual_direction": actual,
                  "actual_goals": {"home": goals[0], "away": goals[1]},
                  "frozen_probabilities": probs,
                  "log_loss": -math.log(max(probs[actual], 1e-15)),
                  "multiclass_brier": sum((probs[k]-(k == actual))**2 for k in "HDA"),
                  "top_choice_correct": winner},
    }


def pending(mid):
    return {"match_id": mid, "status": "POSTMATCH_EVIDENCE_PENDING",
            "direction": "NO_CALL", "production_ready": False}


def outcome_run(rid=RID1, rows=None, digest=None):
    rows = [done(FIRST), done(SECOND, goals=(1, 1))] if rows is None else rows
    return {"status": "REAL_ESPN_POSTMATCH_RESEARCH_NOT_PRODUCTION",
            "forward_run_id": rid, "frozen_index_sha256": digest or ("a"*64 if rid == RID1 else "b"*64),
            "total_frozen": len(rows), "fixtures": rows,
            "publisher_identity_authenticated": False,
            "source_timestamps_independently_attested": False,
            "independent_untouched_holdout_verified": False,
            "official_m100_release_gate_changed": False,
            "official_m100_scored": 0, "production_ready": False}


def evaluate(reports=None, *, registry=None, selected=None):
    return evaluate_unique_forward_cohort(
        reg() if registry is None else registry,
        {} if reports is None else reports,
        selected_run_ids=[RID1, RID2] if selected is None else selected)


class DistinctForwardResearchTests(unittest.TestCase):
    def test_real_registry_shape_46_occurrences_are_2_not_4_unique_cases(self):
        result = evaluate()
        self.assertEqual(result["research_registry_runs"], 2)
        self.assertEqual(result["distinct_frozen_fixtures"], 2)
        self.assertEqual(result["redundant_run_fixture_occurrences_excluded"], 2)
        self.assertEqual(result["internally_consistent_native_source_research_scores"], 0)
        self.assertIsNone(result["descriptive_accuracy_only_if_all_distinct_complete"])
        self.assertFalse(result["production_ready"])

    def test_completed_earliest_run_only_counts_each_match_once(self):
        result = evaluate({RID1: outcome_run(RID1), RID2: outcome_run(RID2)})
        self.assertEqual(result["distinct_frozen_fixtures"], 2)
        self.assertEqual(result["internally_consistent_native_source_research_scores"], 2)
        self.assertEqual(result["redundant_run_fixture_occurrences_excluded"], 2)
        metrics = result["descriptive_accuracy_only_if_all_distinct_complete"]
        self.assertEqual(metrics["unique_fixtures"], 2)
        self.assertEqual(metrics["top_choice_accuracy"], 0.5)
        self.assertEqual(metrics["actual_HDA_counts"], {"H": 1, "D": 1})
        self.assertFalse(result["out_of_sample_independence_verified"])
        self.assertFalse(result["official_M100_accuracy_changed"])

    def test_later_run_cannot_replace_missing_earliest_artifact(self):
        report = evaluate({RID2: outcome_run(RID2)})
        self.assertEqual(report["internally_consistent_native_source_research_scores"], 0)
        self.assertEqual(report["unresolved_distinct_fixtures"], 2)
        self.assertIsNone(report["descriptive_accuracy_only_if_all_distinct_complete"])
        self.assertTrue(all(x["earliest_declared_freeze_run"] == RID1 for x in report["unique_cases"]))

    def test_later_win_cannot_replace_pending_earlier_result(self):
        result = evaluate({
            RID1: outcome_run(RID1, [pending(FIRST), done(SECOND)]),
            RID2: outcome_run(RID2)})
        self.assertEqual(result["internally_consistent_native_source_research_scores"], 1)
        self.assertEqual(result["unresolved_distinct_fixtures"], 1)
        self.assertIsNone(result["descriptive_accuracy_only_if_all_distinct_complete"])

    def test_owner_uses_time_not_accidental_registry_order(self):
        result = evaluate({RID1: outcome_run(RID1)}, registry=reg(reverse=True))
        self.assertTrue(all(x["earliest_declared_freeze_run"] == RID1 for x in result["unique_cases"]))
        self.assertEqual(result["internally_consistent_native_source_research_scores"], 2)

    def test_earlier_owner_outside_selected_window_is_unresolved(self):
        result = evaluate({RID2: outcome_run(RID2)}, selected=[RID2])
        self.assertEqual(result["distinct_frozen_fixtures"], 2)
        self.assertEqual(result["redundant_run_fixture_occurrences_excluded"], 0)
        self.assertEqual(result["unresolved_distinct_fixtures"], 2)
        self.assertEqual(result["unique_cases"][0]["reason"],
                         "earliest_run_outside_selected_window")

    def test_one_run_unique_cohort_is_evaluated_once(self):
        result = evaluate({RID1: outcome_run(RID1)}, selected=[RID1])
        self.assertEqual(result["distinct_frozen_fixtures"], 2)
        self.assertEqual(result["redundant_run_fixture_occurrences_excluded"], 0)
        self.assertEqual(result["descriptive_accuracy_only_if_all_distinct_complete"]["unique_fixtures"], 2)

    def test_inconsistent_claimed_logloss_blocks_whole_cohort_accuracy(self):
        r = outcome_run()
        r["fixtures"][0]["score"]["log_loss"] = 0
        result = evaluate({RID1:r})
        self.assertEqual(result["unresolved_distinct_fixtures"], 1)
        self.assertIsNone(result["descriptive_accuracy_only_if_all_distinct_complete"])

    def test_forged_brier_or_win_boolean_blocks_metrics(self):
        for field, value in (("multiclass_brier", -1), ("top_choice_correct", True)):
            r = outcome_run()
            r["fixtures"][1]["score"][field] = value
            with self.subTest(field=field):
                result = evaluate({RID1:r})
                self.assertEqual(result["unresolved_distinct_fixtures"], 1)
                self.assertIsNone(result["descriptive_accuracy_only_if_all_distinct_complete"])

    def test_wrong_actual_direction_relative_to_fulltime_goals(self):
        r = outcome_run()
        r["fixtures"][0]["score"]["actual_direction"] = "A"
        result = evaluate({RID1:r})
        self.assertEqual(result["unresolved_distinct_fixtures"], 1)

    def test_invalid_probability_mass_is_not_recalculated(self):
        r = outcome_run()
        r["fixtures"][0]["score"]["frozen_probabilities"]["H"] = 1.7
        result = evaluate({RID1:r})
        self.assertEqual(result["internally_consistent_native_source_research_scores"], 1)

    def test_mismatched_raw_native_sha_never_counts(self):
        r = outcome_run()
        r["fixtures"][0]["raw_espn_body_sha256"] = "not-valid"
        result = evaluate({RID1:r})
        self.assertEqual(result["internally_consistent_native_source_research_scores"], 1)

    def test_claiming_source_authenticated_never_promotes_research(self):
        r = outcome_run()
        r["fixtures"][0]["source_identity_authenticated"] = True
        result = evaluate({RID1:r})
        self.assertEqual(result["unresolved_distinct_fixtures"], 1)
        self.assertFalse(result["production_ready"])

    def test_mismatched_registry_index_sha_is_hard_error(self):
        r = outcome_run()
        r["frozen_index_sha256"] = "e"*64
        with self.assertRaisesRegex(ValueError, "unbound_or_production"):
            evaluate({RID1:r})

    def test_report_cannot_add_unfrozen_fixture(self):
        r = outcome_run()
        r["fixtures"][1]["match_id"] = "espn:ita.1:123"
        with self.assertRaisesRegex(ValueError, "altered_postmatch"):
            evaluate({RID1:r})

    def test_report_cannot_duplicate_one_match_inside_same_run(self):
        r = outcome_run()
        r["fixtures"][1]["match_id"] = FIRST
        with self.assertRaisesRegex(ValueError, "altered_postmatch"):
            evaluate({RID1:r})

    def test_registry_duplicate_fixtures_fail_closed(self):
        registry = reg()
        registry["runs"][0]["frozen_match_ids"] = [FIRST, FIRST]
        with self.assertRaisesRegex(ValueError, "invalid_frozen_run"):
            evaluate(registry=registry)

    def test_registry_duplicate_run_identifiers_fail_closed(self):
        registry = reg()
        registry["runs"][1]["run_id"] = RID1
        with self.assertRaisesRegex(ValueError, "duplicate_or_production"):
            evaluate(registry=registry)

    def test_untrusted_naive_registry_clock_is_rejected(self):
        registry = reg()
        registry["runs"][0]["analysis_run_started_at_utc"] = "2026-10-23T15:55:24"
        with self.assertRaisesRegex(ValueError, "unaware"):
            evaluate(registry=registry)

    def test_empty_selection_has_no_metrics_and_no_fake_accuracy(self):
        result = evaluate({}, selected=[])
        self.assertEqual(result["distinct_frozen_fixtures"], 0)
        self.assertFalse(result["all_distinct_fixtures_verified"])
        self.assertIsNone(result["descriptive_accuracy_only_if_all_distinct_complete"])

    def test_no_new_run_forecast_is_relabelled_official(self):
        result = evaluate({RID1: outcome_run()}, selected=[RID1])
        self.assertFalse(result["source_publisher_authenticated"])
        self.assertFalse(result["source_clock_authenticated"])
        self.assertFalse(result["out_of_sample_independence_verified"])
        self.assertEqual(result["official_release_gate_matches_scored"], 0)

    def test_unknown_selected_run_rejected(self):
        with self.assertRaisesRegex(ValueError, "exact_registry_subset"):
            evaluate(selected=["99999999999"])

    def test_repeated_selected_run_rejected(self):
        with self.assertRaisesRegex(ValueError, "exact_registry_subset"):
            evaluate(selected=[RID1, RID1])

    def test_comparison_does_not_mutate_evidence(self):
        registry = reg()
        reports = {RID1:outcome_run()}
        before = copy.deepcopy((registry, reports))
        evaluate(reports, registry=registry, selected=[RID1])
        self.assertEqual((registry, reports), before)


if __name__ == "__main__":
    unittest.main()
