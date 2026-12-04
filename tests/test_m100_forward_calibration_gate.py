"""Immutable prospective forecast error and calibration research gates.

Fixtures in these tests are synthetic. The real committed 34/15/19 cohort is
tested only for explicitly withheld accuracy, never made to look complete.
"""
import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

from scripts.m100_forward_calibration_gate import audit, main
from scripts.m100_unique_forward_cohort import evaluate_unique_forward_cohort
from test_m100_forward_scorecard_health import summary
from test_m100_unique_forward_cohort import (
    RID1, RID2, FIRST, SECOND, reg, done, pending, outcome_run,
)

ROOT = Path(__file__).resolve().parents[1]


def bound_review(doc):
    """Supply actual per-run counts normally written by the source collector."""
    scored = sum(x["status"] == "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY"
                 for x in doc["fixtures"])
    doc["research_scored"] = scored
    doc["unresolved_frozen"] = doc["total_frozen"] - scored
    doc["all_frozen_matches_scored"] = (doc["total_frozen"] > 0
                                          and doc["unresolved_frozen"] == 0)
    return doc


def source_reports(*, partial=False, selected=None):
    selected = [RID1] if selected is None else selected
    rows = [done(FIRST), pending(SECOND) if partial else done(SECOND, goals=(1, 1))]
    raw = {RID1: bound_review(outcome_run(RID1, rows))}
    return reg(), summary(rows_first=rows, selected=selected), raw


def large_complete(n=100, *, thin_bin=False):
    registry = reg()
    registry["runs"] = [copy.deepcopy(registry["runs"][0])]
    mids = [f"espn:eng.1:{60000000 + i}" for i in range(n)]
    registry["runs"][0]["frozen_match_ids"] = mids
    registry["runs"][0]["frozen_match_count"] = n
    rows = []
    for i, mid in enumerate(mids):
        p = ({"H": .9, "D": .05, "A": .05} if thin_bin and i < 5
             else {"H": .5, "D": .3, "A": .2})
        rows.append(done(mid, probabilities=p, goals=(2, 1) if i % 2 else (1, 1)))
    raw = {RID1: bound_review(outcome_run(RID1, rows))}
    diag = evaluate_unique_forward_cohort(registry, raw, selected_run_ids=[RID1])
    brief = [{
        "forward_run_id": RID1,
        "total_frozen": n,
        "research_scored": n,
        "unresolved_frozen": 0,
        "all_frozen_matches_scored": True,
        "frozen_index_sha256": "a"*64,
    }]
    doc = {
        "status": "REAL_90MIN_RESEARCH_OUTCOMES_NOT_PRODUCTION",
        "selected_run_ids": [RID1],
        "reports": brief,
        "missing_artifact_or_review_runs": [],
        "distinct_fixture_research_diagnostic": diag,
        "source_identity_authenticated": False,
        "source_clocks_authenticated": False,
        "untouched_out_of_sample_verified": False,
        "production_ready": False,
        "official_m100_release_gate_modified": False,
    }
    return registry, doc, raw


class M100CalibrationGateTests(unittest.TestCase):
    def test_partial_origins_withhold_hit_rate_brier_and_calibration(self):
        registry, doc, raw = source_reports(partial=True)
        result = audit(registry, doc, raw)
        self.assertEqual(result["registry_unique_fixtures"], 2)
        self.assertEqual(result["internally_scored_earliest_fixtures"], 1)
        self.assertEqual(result["unresolved_registry_unique_fixtures"], 1)
        self.assertEqual(result["status"], "INCOMPLETE_COHORT_METRICS_WITHHELD")
        self.assertIsNone(result["overall_research_metrics"])
        self.assertIsNone(result["confidence_reliability_diagnostic"])
        self.assertFalse(result["official_M100_accuracy_changed"])
        self.assertFalse(result["production_ready"])

    def test_full_small_cohort_has_descriptive_scores_but_no_calibration(self):
        registry, doc, raw = source_reports()
        result = audit(registry, doc, raw)
        self.assertEqual(result["status"], "COMPLETE_RESEARCH_DESCRIPTIVE_NOT_PRODUCTION")
        m = result["overall_research_metrics"]
        self.assertEqual(m["unique_fixtures"], 2)
        self.assertAlmostEqual(m["top_choice_accuracy"], .5)
        self.assertAlmostEqual(m["uniform_1x2_reference_brier"], 2/3)
        self.assertAlmostEqual(m["uniform_1x2_reference_log_loss"], math.log(3))
        self.assertIsNone(result["confidence_reliability_diagnostic"])
        self.assertFalse(result["true_untouched_out_of_sample_verified"])

    def test_review_of_redundant_later_freeze_cannot_double_count(self):
        registry, doc, raw = source_reports()
        doc["selected_run_ids"] = [RID1, RID2]
        later = bound_review(outcome_run(RID2))
        raw[RID2] = later
        doc = summary(rows_first=[done(FIRST), done(SECOND, goals=(1, 1))],
                      selected=[RID1, RID2])
        result = audit(registry, doc, raw)
        self.assertEqual(result["overall_research_metrics"]["unique_fixtures"], 2)
        self.assertFalse(result["production_ready"])

    def test_raw_probability_score_changed_after_summary_rejected(self):
        registry, doc, raw = source_reports()
        raw[RID1]["fixtures"][0]["score"]["frozen_probabilities"] = {
            "H": .4, "D": .4, "A": .2,
        }
        with self.assertRaisesRegex(ValueError, "not_reproducible"):
            audit(registry, doc, raw)

    def test_outcome_score_tamper_after_summary_rejected(self):
        registry, doc, raw = source_reports()
        raw[RID1]["fixtures"][0]["score"]["actual_goals"] = {
            "home": 0, "away": 2,
        }
        with self.assertRaisesRegex(ValueError, "not_reproducible"):
            audit(registry, doc, raw)

    def test_claimed_partial_hit_rate_is_blocked_even_when_one_win(self):
        registry, doc, raw = source_reports(partial=True)
        doc["distinct_fixture_research_diagnostic"][
            "descriptive_accuracy_only_if_all_distinct_complete"] = {
                "unique_fixtures": 1, "top_choice_accuracy": 1.0,
            }
        with self.assertRaisesRegex(ValueError, "incomplete_cases_promoted"):
            audit(registry, doc, raw)

    def test_missing_original_review_cannot_use_compact_summary_as_evidence(self):
        registry, doc, raw = source_reports()
        with self.assertRaisesRegex(ValueError, "raw_review_presence_disagrees"):
            audit(registry, doc, {})

    def test_external_unselected_later_review_rejected(self):
        registry, doc, raw = source_reports()
        raw[RID2] = outcome_run(RID2)
        with self.assertRaisesRegex(ValueError, "unbound_or_unselected_original_review"):
            audit(registry, doc, raw)

    def test_first_freeze_index_digest_must_equal_registered_owner(self):
        registry, doc, raw = source_reports()
        raw[RID1]["frozen_index_sha256"] = "f"*64
        with self.assertRaisesRegex(ValueError, "raw_run_review_counts_disagree"):
            audit(registry, doc, raw)

    def test_unreviewed_new_primary_disables_whole_registry_research_stats(self):
        registry, doc, raw = source_reports()
        registry["runs"].append({
            "run_id": "59999999999",
            "analysis_run_started_at_utc": "2026-10-24T06:00:00Z",
            "index_sha256": "c"*64,
            "frozen_match_ids": ["espn:fra.1:67891011"],
            "frozen_match_count": 1, "production_ready": False,
        })
        # When another unique primary freeze is registered after the review,
        # it becomes an explicit coverage gap. Previously complete descriptive
        # metrics must be withheld until the whole registry is covered.
        result = audit(registry, doc, raw)
        self.assertEqual(result["status"], "INCOMPLETE_COHORT_METRICS_WITHHELD")
        self.assertEqual(result["unresolved_registry_unique_fixtures"], 1)
        self.assertIsNone(result["overall_research_metrics"])
        self.assertIsNone(result["confidence_reliability_diagnostic"])

    def test_completed_hundred_original_fixtures_enable_descriptive_bins(self):
        registry, doc, raw = large_complete(100)
        result = audit(registry, doc, raw)
        self.assertTrue(result["all_registry_unique_earliest_fixtures_complete"])
        self.assertEqual(result["overall_research_metrics"]["unique_fixtures"], 100)
        cal = result["confidence_reliability_diagnostic"]
        self.assertEqual(cal["status"],
                         "DESCRIPTIVE_CONFIDENCE_RELIABILITY_NOT_INDEPENDENT")
        self.assertAlmostEqual(sum(b["observations"] for b in cal["confidence_bins"]), 100)
        self.assertGreaterEqual(cal["confidence_expected_calibration_error"], 0)
        self.assertFalse(cal["independent_holdout_verified"])

    def test_small_high_confidence_bin_disables_calibration_even_for_100(self):
        registry, doc, raw = large_complete(100, thin_bin=True)
        result = audit(registry, doc, raw)
        self.assertIsNone(result["confidence_reliability_diagnostic"])
        self.assertIsNotNone(result["overall_research_metrics"])

    def test_calibration_minimum_cannot_be_one_or_boolean(self):
        registry, doc, raw = source_reports()
        for value in (0, 1, 29, True, None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "sample_requirement"):
                audit(registry, doc, raw, min_calibration_n=value)

    def test_original_evidence_not_mutated_by_calibration(self):
        registry, doc, raw = source_reports()
        previous = copy.deepcopy((registry, doc, raw))
        audit(registry, doc, raw)
        self.assertEqual((registry, doc, raw), previous)

    def test_real_committed_summary_prevents_partial_accuracy(self):
        registry = json.loads((ROOT/"data/matches/m100_forward_freeze_registry.json").read_text())
        doc = json.loads((ROOT/"data/matches/m100_real_postmatch_latest.json").read_text())
        # The full original per-run captured reports are intentionally
        # distributed as 90-day GitHub Actions artifacts, not present in repo.
        # An empty original-review map must NOT allow metrics from the compact
        # published summary even if it contains some scored cases.
        with self.assertRaisesRegex(ValueError, "raw_review_presence_disagrees"):
            audit(registry, doc, {})

    def test_cli_writes_once_and_refuses_overwrite(self):
        registry, doc, raw = source_reports(partial=True)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/"runs"/RID1).mkdir(parents=True)
            (root/"registry.json").write_text(json.dumps(registry))
            (root/"summary.json").write_text(json.dumps(doc))
            (root/"runs"/RID1/"research_postmatch_review.json").write_text(
                json.dumps(raw[RID1]))
            argv = [
                "--registry", str(root/"registry.json"),
                "--summary", str(root/"summary.json"),
                "--review-root", str(root/"runs"),
                "--output", str(root/"calibration.json"),
            ]
            self.assertEqual(main(argv), 0)
            first = (root/"calibration.json").read_bytes()
            self.assertEqual(main(argv), 2)
            self.assertEqual((root/"calibration.json").read_bytes(), first)
            self.assertIsNone(json.loads(first)["overall_research_metrics"])


if __name__ == "__main__":
    unittest.main()
