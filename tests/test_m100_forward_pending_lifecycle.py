"""Earliest immutable research fixture lifecycle and honest outcome-readiness audit.

All captured timestamps/provider identities remain non-authenticated declarations.
Tests never invent a real 90-minute score for pending fixtures.
"""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.m100_forward_review_selection import select
from scripts.m100_forward_pending_lifecycle import inspect, main
from test_m100_unique_forward_cohort import RID1, RID2, FIRST, SECOND, reg, done, outcome_run

NOT_STARTED = "2026-10-25T02:46:00Z"
AFTER_FIRST = "2026-10-25T14:00:00Z"
AFTER_ALL = "2026-10-25T17:00:00Z"
FIRST_KICKOFF = "2026-10-25T11:30:00Z"
SECOND_KICKOFF = "2026-10-25T14:00:00Z"


def _with_counts(doc):
    doc["research_scored"] = sum(
        x["status"] == "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY"
        for x in doc["fixtures"])
    doc["unresolved_frozen"] = doc["total_frozen"] - doc["research_scored"]
    return doc


def setup(*, frozen_status="AWAITING_POSSIBLE_FULL_TIME", clock=NOT_STARTED):
    registry = reg()
    raw = json.dumps({
        "github_run_id": RID1,
        "status": "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION",
        "production_ready": False,
        "m100_release_gate_remains_closed": True,
        "frozen_research_forecasts": 2,
        "fixtures": [
            {"match_id": FIRST, "status": "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY",
             "espn_kickoff_utc": FIRST_KICKOFF, "manifest_sha256": "3" * 64},
            {"match_id": SECOND, "status": "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY",
             "espn_kickoff_utc": SECOND_KICKOFF, "manifest_sha256": "3" * 64},
        ],
    }, sort_keys=True).encode()
    registry["runs"][0]["index_sha256"] = hashlib.sha256(raw).hexdigest()
    selection = select(registry, now_utc=clock)
    rows = [{"match_id": x, "status": frozen_status,
             "direction": "NO_CALL", "production_ready": False}
            for x in (FIRST, SECOND)]
    report = outcome_run(RID1, rows, digest=registry["runs"][0]["index_sha256"])
    report["evaluated_at_utc"] = clock
    return registry, selection, {RID1: raw}, {RID1: _with_counts(report)}


class ForwardPendingLifecycleTests(unittest.TestCase):
    def test_realistic_19_pending_before_kickoff_are_normal_not_missing(self):
        registry, selection, archives, reports = setup()
        out = inspect(registry, selection, original_indexes=archives,
                      reviews=reports, now_utc=NOT_STARTED)
        self.assertEqual(out["lifecycle_counts"], {"NOT_KICKED_OFF": 2})
        self.assertEqual(out["selected_distinct_fixtures"], 2)
        self.assertEqual(out["internally_scored_fixtures"], 0)
        self.assertEqual(out["unresolved_selected_fixtures"], 2)
        self.assertEqual(out["next_possible_fulltime_recheck_utc"],
                         "2026-10-25T13:30:00+00:00")
        self.assertFalse(out["official_m100_accuracy_authorized"])

    def test_started_but_guard_window_has_not_elapsed(self):
        registry, selection, archives, reports = setup()
        out = inspect(registry, selection, original_indexes=archives,
                      reviews=reports, now_utc="2026-10-25T12:00:00Z")
        self.assertEqual(out["lifecycle_counts"],
                         {"MAY_BE_PLAYING": 1, "NOT_KICKED_OFF": 1})

    def test_old_before_kickoff_review_due_recheck_cannot_claim_a_score(self):
        registry, selection, archives, reports = setup()
        out = inspect(registry, selection, original_indexes=archives,
                      reviews=reports, now_utc=AFTER_FIRST)
        # The second match kicks off exactly at 14:00 UTC: it is no longer
        # pre-kickoff, but still inside the +2h fulltime evidence guard.
        self.assertEqual(out["lifecycle_counts"],
                         {"DUE_TO_RECHECK_FINAL_SOURCE": 1, "MAY_BE_PLAYING": 1})

    def test_after_fulltime_but_no_source_proof_is_pending(self):
        registry, selection, archives, reports = setup(
            frozen_status="POSTMATCH_EVIDENCE_PENDING", clock=AFTER_ALL)
        out = inspect(registry, selection, original_indexes=archives,
                      reviews=reports, now_utc=AFTER_ALL)
        self.assertEqual(out["lifecycle_counts"],
                         {"90MIN_FINAL_SOURCE_NOT_CONFIRMED": 2})
        self.assertEqual(out["internally_scored_fixtures"], 0)

    def test_internally_scored_with_hashes_is_not_independently_authenticated(self):
        registry, selection, archives, reports = setup(
            frozen_status="POSTMATCH_EVIDENCE_PENDING", clock=AFTER_ALL)
        reports[RID1] = _with_counts(outcome_run(
            RID1, [done(FIRST), done(SECOND)],
            digest=registry["runs"][0]["index_sha256"]))
        reports[RID1]["evaluated_at_utc"] = AFTER_ALL
        out = inspect(registry, selection, original_indexes=archives,
                      reviews=reports, now_utc=AFTER_ALL)
        self.assertEqual(out["internally_scored_fixtures"], 2)
        self.assertEqual(out["unresolved_selected_fixtures"], 0)
        self.assertFalse(out["historical_provenance_authenticated"])
        self.assertFalse(out["production_ready"])
        self.assertFalse(out["official_m100_accuracy_authorized"])

    def test_score_claimed_before_guard_time_is_rejected(self):
        registry, selection, archives, reports = setup()
        reports[RID1] = _with_counts(outcome_run(
            RID1, [done(FIRST), done(SECOND)],
            digest=registry["runs"][0]["index_sha256"]))
        reports[RID1]["evaluated_at_utc"] = NOT_STARTED
        with self.assertRaisesRegex(ValueError, "before_fulltime_guard"):
            inspect(registry, selection, original_indexes=archives,
                    reviews=reports, now_utc=NOT_STARTED)

    def test_missing_original_artifact_is_source_gap_not_synthetic_kickoff(self):
        registry, selection, archives, reports = setup()
        out = inspect(registry, selection, original_indexes={},
                      reviews={}, now_utc=NOT_STARTED)
        self.assertEqual(out["lifecycle_counts"],
                         {"ORIGINAL_FROZEN_INDEX_UNAVAILABLE": 2})
        self.assertTrue(all(x["kickoff_utc"] is None for x in out["fixtures"]))
        self.assertEqual(out["internally_scored_fixtures"], 0)

    def test_missing_review_artifact_stays_unscored_even_if_freeze_exists(self):
        registry, selection, archives, reports = setup()
        out = inspect(registry, selection, original_indexes=archives,
                      reviews={}, now_utc=NOT_STARTED)
        self.assertEqual(out["lifecycle_counts"],
                         {"POSTMATCH_REVIEW_ARTIFACT_MISSING": 2})

    def test_changed_frozen_index_content_hash_fails_closed(self):
        registry, selection, archives, reports = setup()
        original = json.loads(archives[RID1])
        original["fixtures"][0]["espn_kickoff_utc"] = "2026-10-25T11:31:00Z"
        archives[RID1] = json.dumps(original).encode()
        with self.assertRaisesRegex(ValueError, "modified_frozen_research_index"):
            inspect(registry, selection, original_indexes=archives,
                    reviews=reports, now_utc=NOT_STARTED)

    def test_incorrect_review_original_index_sha_blocks(self):
        registry, selection, archives, reports = setup()
        reports[RID1]["frozen_index_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "unbound_or_production_promoted"):
            inspect(registry, selection, original_indexes=archives,
                    reviews=reports, now_utc=NOT_STARTED)

    def test_registry_earliest_owner_must_not_be_replaced_by_later_run(self):
        registry, selection, archives, reports = setup()
        wrong = copy.deepcopy(selection)
        wrong["selected_primary_run_ids"] = [RID2]
        with self.assertRaisesRegex(ValueError, "review_selection_disagrees"):
            inspect(registry, wrong, original_indexes=archives,
                    reviews=reports, now_utc=NOT_STARTED)

    def test_undocumented_production_promotion_of_review_is_hard_error(self):
        registry, selection, archives, reports = setup()
        reports[RID1]["production_ready"] = True
        with self.assertRaisesRegex(ValueError, "production_promoted"):
            inspect(registry, selection, original_indexes=archives,
                    reviews=reports, now_utc=NOT_STARTED)

    def test_pending_review_status_after_2h_without_source_check_is_invalid(self):
        registry, selection, archives, reports = setup(clock=AFTER_ALL)
        with self.assertRaisesRegex(ValueError, "stale_wait_status"):
            inspect(registry, selection, original_indexes=archives,
                    reviews=reports, now_utc=AFTER_ALL)

    def test_postmatch_pending_claimed_before_2h_is_invalid(self):
        registry, selection, archives, reports = setup(
            frozen_status="POSTMATCH_EVIDENCE_PENDING", clock=NOT_STARTED)
        with self.assertRaisesRegex(ValueError, "before_fulltime_guard"):
            inspect(registry, selection, original_indexes=archives,
                    reviews=reports, now_utc=NOT_STARTED)

    def test_duplicate_case_or_mismatched_review_denominator_rejected(self):
        registry, selection, archives, reports = setup()
        reports[RID1]["fixtures"][1] = copy.deepcopy(reports[RID1]["fixtures"][0])
        with self.assertRaisesRegex(ValueError, "duplicate_or_missing"):
            inspect(registry, selection, original_indexes=archives,
                    reviews=reports, now_utc=NOT_STARTED)

    def test_cli_generates_only_once_with_original_sha_bound_indexes(self):
        registry, selection, archives, reports = setup()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/"freezes"/RID1).mkdir(parents=True)
            (root/"reviews"/RID1).mkdir(parents=True)
            (root/"registry.json").write_text(json.dumps(registry))
            (root/"selection.json").write_text(json.dumps(selection))
            (root/"freezes"/RID1/"frozen_research_index.json").write_bytes(archives[RID1])
            (root/"reviews"/RID1/"research_postmatch_review.json").write_text(
                json.dumps(reports[RID1]))
            argv = ["--registry", str(root/"registry.json"),
                    "--selection", str(root/"selection.json"),
                    "--frozen-root", str(root/"freezes"),
                    "--review-root", str(root/"reviews"),
                    "--output", str(root/"lifecycle.json")]
            self.assertEqual(main(argv), 0)
            before = (root/"lifecycle.json").read_bytes()
            self.assertEqual(main(argv), 2)
            self.assertEqual((root/"lifecycle.json").read_bytes(), before)

    def test_workflow_runs_lifecycle_gate_before_publishing(self):
        flow = (Path(__file__).resolve().parents[1] /
                ".github/workflows/m100-forward-postmatch.yml").read_text()
        self.assertIn("id: lifecycle", flow)
        self.assertIn("python scripts/m100_forward_pending_lifecycle.py", flow)
        self.assertIn("steps.lifecycle.outcome == 'success'", flow)
        self.assertIn("data/matches/m100_forward_pending_lifecycle.json", flow)


if __name__ == "__main__":
    unittest.main()
