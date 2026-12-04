"""Original earliest-frozen research score references are never overwritten.

Source-byte claims remain unauthenticated; this file stores only compact
hash-bound score references, NOT original ESPN HTTP responses or a new
production-valid dataset.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.m100_first_confirmed_outcome_ledger import blank, merge, validate, main
from test_m100_unique_forward_cohort import (
    RID1, RID2, FIRST, SECOND, reg, done, pending, outcome_run,
)

ROOT = Path(__file__).resolve().parents[1]
CURRENT_RUN = "40199999888"


def research_reviews(rows=None):
    values = [done(FIRST), pending(SECOND)] if rows is None else rows
    r = outcome_run(RID1, values)
    r["research_scored"] = sum(x["status"] ==
        "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY" for x in values)
    r["unresolved_frozen"] = len(values)-r["research_scored"]
    r["all_frozen_matches_scored"] = r["research_scored"] == len(values)
    return {RID1: (r, json.dumps(r, sort_keys=True).encode("utf-8"))}


class M100FirstConfirmedScoreRetentionTests(unittest.TestCase):
    def test_first_confirmation_persists_without_any_claim_to_original_bytes(self):
        saved, a = merge(reg(), blank(), research_reviews(),
                         current_postmatch_run_id=CURRENT_RUN)
        self.assertEqual(a["new_first_research_score_references"], 1)
        self.assertEqual(a["previously_recorded_not_reconfirmed_in_current_review"], 0)
        self.assertEqual(saved["cases"][0]["match_id"], FIRST)
        self.assertFalse(saved["full_original_espn_response_bytes_persisted"])
        self.assertFalse(saved["official_m100_accuracy_authorized"])
        self.assertEqual(validate(reg(), saved)["persistent_first_confirmed_score_references"], 1)

    def test_past_verified_reference_survives_later_espn_network_outage(self):
        baseline, _ = merge(reg(), blank(), research_reviews(),
                            current_postmatch_run_id=CURRENT_RUN)
        saved, audit = merge(reg(), baseline,
                             research_reviews([pending(FIRST), pending(SECOND)]),
                             current_postmatch_run_id="40200000000")
        self.assertEqual(saved, baseline)
        self.assertEqual(audit["previously_recorded_not_reconfirmed_in_current_review"], 1)
        self.assertEqual(audit["current_reconfirmed_earliest_fixtures"], 0)
        self.assertFalse(audit["whole_cohort_accuracy_authorized"])

    def test_reconfirmed_matching_score_keeps_first_original_receipt_sha(self):
        baseline, _ = merge(reg(), blank(), research_reviews(),
                            current_postmatch_run_id=CURRENT_RUN)
        changed = done(FIRST)
        changed["raw_espn_body_sha256"] = "4"*64
        saved, audit = merge(
            reg(), baseline, research_reviews([changed, pending(SECOND)]),
            current_postmatch_run_id="40200000000")
        self.assertEqual(saved, baseline)
        self.assertEqual(audit["current_reconfirmed_earliest_fixtures"], 1)
        self.assertEqual(saved["cases"][0]["first_captured_original_espn_response_sha256"],
                         "1"*64)

    def test_provider_outcome_change_is_conflict_not_silent_overwrite(self):
        baseline, _ = merge(reg(), blank(), research_reviews(),
                            current_postmatch_run_id=CURRENT_RUN)
        changed = done(FIRST, goals=(0, 2))
        with self.assertRaisesRegex(ValueError, "conflicting_frozen_result"):
            merge(reg(), baseline,
                  research_reviews([changed, pending(SECOND)]),
                  current_postmatch_run_id="40200000000")

    def test_provider_probability_change_cannot_revise_original_forecast(self):
        baseline, _ = merge(reg(), blank(), research_reviews(),
                            current_postmatch_run_id=CURRENT_RUN)
        changed = done(FIRST, probabilities={"H": .1, "D": .2, "A": .7})
        with self.assertRaisesRegex(ValueError, "conflicting_frozen_result"):
            merge(reg(), baseline, research_reviews([changed, pending(SECOND)]),
                  current_postmatch_run_id="40200000000")

    def test_modified_case_after_saved_hash_rejected(self):
        saved, _ = merge(reg(), blank(), research_reviews(),
                         current_postmatch_run_id=CURRENT_RUN)
        saved["cases"][0]["actual_goals"]["home"] = 8
        with self.assertRaises(ValueError):
            validate(reg(), saved)

    def test_modified_model_log_loss_even_with_rehashed_record_rejected(self):
        from scripts.m100_first_confirmed_outcome_ledger import sha
        saved, _ = merge(reg(), blank(), research_reviews(),
                         current_postmatch_run_id=CURRENT_RUN)
        saved["cases"][0]["first_recomputed_log_loss"] = 0.0
        saved["cases"][0]["record_sha256"] = sha({
            k:v for k,v in saved["cases"][0].items() if k!="record_sha256"})
        with self.assertRaisesRegex(ValueError, "inconsistent_research_score_formula"):
            validate(reg(), saved)

    def test_first_evidence_cannot_be_rebound_to_later_registered_run(self):
        saved, _ = merge(reg(), blank(), research_reviews(),
                         current_postmatch_run_id=CURRENT_RUN)
        saved["cases"][0]["earliest_frozen_run"] = RID2
        with self.assertRaisesRegex(ValueError, "earliest_owner"):
            validate(reg(), saved)

    def test_duplicate_saved_match_id_blocks_archive(self):
        saved, _ = merge(reg(), blank(), research_reviews(),
                         current_postmatch_run_id=CURRENT_RUN)
        saved["cases"].append(copy.deepcopy(saved["cases"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate_persisted_fixture_result"):
            validate(reg(), saved)

    def test_official_score_or_publisher_attestation_not_permitted(self):
        saved, _ = merge(reg(), blank(), research_reviews(),
                         current_postmatch_run_id=CURRENT_RUN)
        for key in ("production_ready", "publisher_identity_authenticated",
                    "full_original_espn_response_bytes_persisted",
                    "official_m100_accuracy_authorized"):
            v = copy.deepcopy(saved)
            v[key] = True
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "contract"):
                validate(reg(), v)

    def test_forged_source_review_sha_or_score_flag_rejected(self):
        cases = research_reviews()
        broken = copy.deepcopy(cases)
        source = broken[RID1][0]
        source["fixtures"][0]["raw_espn_body_sha256"] = "not-a-sha"
        broken[RID1] = (source, json.dumps(source).encode("utf-8"))
        with self.assertRaisesRegex(ValueError, "missing_native_scoreboard_source_bytes_hash"):
            merge(reg(), blank(), broken, current_postmatch_run_id=CURRENT_RUN)

    def test_original_review_raw_bytes_required_to_match_parsed_form(self):
        cases = research_reviews()
        obj = copy.deepcopy(cases[RID1][0])
        obj["fixtures"][0]["score"]["actual_goals"]["home"] = 42
        with self.assertRaisesRegex(ValueError, "review_bytes_and_parsed_case_disagree"):
            merge(reg(), blank(), {RID1:(obj, cases[RID1][1])},
                  current_postmatch_run_id=CURRENT_RUN)

    def test_later_freeze_never_counts_as_new_original_result(self):
        cases = research_reviews()
        cases[RID2] = (outcome_run(RID2), b"")
        # Invalid raw JSON for later record is fail closed, rather than
        # silently treating later replay as a valid original evidence source.
        with self.assertRaises(ValueError):
            merge(reg(), blank(), cases, current_postmatch_run_id=CURRENT_RUN)

    def test_real_committed_registry_is_valid_with_empty_reference_archive(self):
        registry = json.loads((ROOT/"data/matches/m100_forward_freeze_registry.json").read_text())
        report = validate(registry, blank())
        self.assertGreater(report["registered_distinct_fixtures"], 0)
        self.assertEqual(report["persistent_first_confirmed_score_references"], 0)
        self.assertFalse(report["production_ready"])

    def test_cli_generates_stable_archive_and_never_overwrites_prior_output(self):
        registry = reg()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"r"/RID1).mkdir(parents=True)
            (root/"registry.json").write_text(json.dumps(registry))
            (root/"r"/RID1/"research_postmatch_review.json").write_bytes(
                research_reviews()[RID1][1])
            cmd = ["--registry", str(root/"registry.json"),
                   "--existing", str(root/"nonexisting.json"),
                   "--review-root", str(root/"r"),
                   "--current-workflow-run", CURRENT_RUN,
                   "--output", str(root/"saved.json"),
                   "--audit-output", str(root/"audit.json")]
            self.assertEqual(main(cmd), 0)
            recorded = (root/"saved.json").read_bytes()
            audit = json.loads((root/"audit.json").read_bytes())
            self.assertEqual(audit["new_first_research_score_references"], 1)
            self.assertEqual(main(cmd), 2)
            self.assertEqual((root/"saved.json").read_bytes(), recorded)


if __name__ == "__main__":
    unittest.main()
