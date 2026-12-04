"""P4.1 synthetic cohort tests; must never authorize production scorecard."""
from __future__ import annotations

import copy
import unittest

from scripts.m100_p41_forward_evidence_gate import audit_forward_evidence


def fixture():
    digest = "a" * 64
    registry = {
        "status": "UNAUTHENTICATED_FORWARD_RESEARCH_RUN_REGISTRY",
        "production_ready": False,
        "runs": [{
            "run_id": "100000000", "index_sha256": digest,
            "analysis_run_started_at_utc": "2026-01-01T10:00:00+00:00",
            "frozen_match_ids": ["espn:eng.1:1", "espn:eng.1:2", "espn:eng.1:3"],
            "frozen_match_count": 3,
            "source_history_verified": False,
            "production_ready": False,
        }],
    }
    frozen = {
        "status": "M100_ORIGINAL_FROZEN_FORECAST_BYTES_RETAINED_RESEARCH_ONLY",
        "production_ready": False, "publisher_identity_authenticated": False,
        "external_timestamp_verified": False,
        "model_commit_identity_authenticated": False,
        "official_m100_accuracy_authorized": False,
        "cases": [{
            "match_id": f"espn:eng.1:{j}",
            "earliest_frozen_run": "100000000",
            "registered_index_sha256": digest,
            "original_frozen_manifest_sha256": "b" * 64,
            "original_frozen_prediction_sha256": "c" * 64,
            "kickoff_utc": "2026-01-02T12:00:00Z",
            "publisher_identity_authenticated": False,
            "external_timestamp_verified": False,
            "production_ready": False,
        } for j in (1, 2)],
    }
    probabilities = {"H": .5, "D": .3, "A": .2}
    brier = (.5 - 1) ** 2 + .3 ** 2 + .2 ** 2
    first = {
        "status": "PERSISTED_FIRST_RESEARCH_SCORE_REFERENCES_UNAUTHENTICATED",
        "production_ready": False,
        "publisher_identity_authenticated": False,
        "source_clocks_independently_attested": False,
        "official_m100_accuracy_authorized": False,
        "cases": [{
            "match_id": "espn:eng.1:1",
            "earliest_frozen_run": "100000000",
            "registered_index_sha256": digest,
            "original_frozen_manifest_sha256": "b" * 64,
            "source_time_authenticated": False,
            "publisher_authenticated": False,
            "production_ready": False,
            "original_frozen_probabilities": probabilities,
            "actual_goals": {"home": 1, "away": 0},
            "actual_direction": "H",
            "first_recomputed_top_choice_correct": True,
            "first_recomputed_brier": brier,
            "first_recomputed_log_loss": -__import__("math").log(.5),
        }],
    }
    lifecycle = {
        "status": "FORWARD_SCOREBOARD_LIFECYCLE_RESEARCH_UNAUTHENTICATED",
        "production_ready": False, "official_m100_accuracy_authorized": False,
        "selected_distinct_fixtures": 2, "internally_scored_fixtures": 1,
        "fixtures": [{
            "match_id": f"espn:eng.1:{j}",
            "lifecycle": ("INTERNALLY_SCORED_UNAUTHENTICATED" if j == 1
                          else "UNRESOLVED"),
            "publisher_time_authenticated": False,
        } for j in (1, 2)],
    }
    return registry, frozen, first, lifecycle


class P41CohortTests(unittest.TestCase):
    def test_incomplete_denominators_explicit(self):
        r = audit_forward_evidence(*fixture())
        self.assertEqual((r["registered_unique_fixtures"],
                          r["original_frozen_forecast_records"],
                          r["first_scored_subset_records"]), (3, 2, 1))
        self.assertEqual(r["registered_without_original_freeze"], ["espn:eng.1:3"])
        self.assertEqual(r["frozen_without_first_score"], ["espn:eng.1:2"])
        self.assertFalse(r["production_ready"])
        self.assertFalse(r["official_1x2_accuracy_authorized"])
        self.assertAlmostEqual(r["internal_research_subset_not_official"]["one_x_two_brier"], .38)

    def test_unknown_or_duplicate_first_match_rejected(self):
        for replacement in ("espn:eng.1:3", "espn:eng.1:99"):
            s = list(fixture())
            s[2]["cases"][0]["match_id"] = replacement
            with self.subTest(replacement=replacement):
                with self.assertRaises(ValueError):
                    audit_forward_evidence(*s)
        s = list(fixture())
        s[2]["cases"].append(copy.deepcopy(s[2]["cases"][0]))
        with self.assertRaises(ValueError):
            audit_forward_evidence(*s)

    def test_timestamp_after_kickoff_rejected(self):
        s = list(fixture())
        s[1]["cases"][0]["kickoff_utc"] = "2026-01-01T01:00:00Z"
        with self.assertRaisesRegex(ValueError, "p41_internal_freeze_clock_not_prior_to_kickoff"):
            audit_forward_evidence(*s)

    def test_unverified_publisher_claim_cannot_be_promoted(self):
        s = list(fixture())
        s[1]["external_timestamp_verified"] = True
        with self.assertRaisesRegex(ValueError, "p41_misleading_publisher"):
            audit_forward_evidence(*s)

    def test_rounding_at_six_decimals_accepted(self):
        s = list(fixture())
        s[2]["cases"][0]["original_frozen_probabilities"]["H"] = .500001
        p = s[2]["cases"][0]["original_frozen_probabilities"]
        s[2]["cases"][0]["first_recomputed_brier"] = sum((p[k] - (k == "H")) ** 2 for k in ("H", "D", "A"))
        s[2]["cases"][0]["first_recomputed_log_loss"] = -__import__("math").log(p["H"])
        audit_forward_evidence(*s)

    def test_large_probability_mass_drift_rejected(self):
        s = list(fixture())
        s[2]["cases"][0]["original_frozen_probabilities"]["H"] = .50002
        with self.assertRaisesRegex(ValueError, "p41_rounded_original_probability_mass_invalid"):
            audit_forward_evidence(*s)

    def test_score_recomputed_brier_tampering_rejected(self):
        s = list(fixture())
        s[2]["cases"][0]["first_recomputed_brier"] = 0.1
        with self.assertRaisesRegex(ValueError, "p41_first_score_proper_metric_drift"):
            audit_forward_evidence(*s)

    def test_lifecycle_scoring_count_must_match(self):
        s = list(fixture())
        s[3]["internally_scored_fixtures"] = 0
        with self.assertRaisesRegex(ValueError, "p41_lifecycle_scored_count_mismatch"):
            audit_forward_evidence(*s)

    def test_missing_original_first_capture_cannot_be_replaced_with_postmatch(self):
        s = list(fixture())
        s[2]["cases"].append(copy.deepcopy(s[2]["cases"][0]))
        s[2]["cases"][1]["match_id"] = "espn:eng.1:2"
        with self.assertRaisesRegex(ValueError, "p41_selected_lifecycle_and_first_score_not_equal"):
            audit_forward_evidence(*s)

    def test_unscored_original_freeze_cannot_disappear_from_lifecycle(self):
        s = list(fixture())
        s[3]["fixtures"] = [s[3]["fixtures"][0]]
        s[3]["selected_distinct_fixtures"] = 1
        with self.assertRaisesRegex(
                ValueError, "p41_selected_lifecycle_omits_or_adds_original_freeze"):
            audit_forward_evidence(*s)

    def test_invalid_actual_direction_rejected(self):
        s = list(fixture())
        s[2]["cases"][0]["actual_direction"] = "D"
        with self.assertRaisesRegex(ValueError, "p41_score_direction_mismatch"):
            audit_forward_evidence(*s)


if __name__ == "__main__":
    unittest.main()
