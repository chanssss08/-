"""M100 Windows postmatch: no source network, no duplicate pooled win rate."""
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.m100_windows_postmatch_runner import collect_reviews

NOW = datetime(2026, 11, 7, 20, tzinfo=timezone.utc)


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n",
                    encoding="utf-8")


def hash_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def prior_run(root, label, *, match="espn:eng.1:1", valid=True,
              frozen_count=1, frozen_probabilities=None):
    batch = Path(root) / label
    frozen = batch / "research_freezes/frozen_research_index.json"
    archive = batch / "research_freezes/freezes" / ("m100-" + "a"*32)
    archive.mkdir(parents=True, exist_ok=True)
    write(archive / "manifest.json", {"immutable_mock_prospective": True})
    write(archive / "prediction.json", {
        "production_ready": False,
        "research_forecast": {"probabilities": (
            frozen_probabilities if frozen_probabilities is not None
            else {"H": 0.6, "D": 0.25, "A": 0.15})},
    })
    write(frozen, {
        "status": "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION",
        "production_ready": False, "frozen_research_forecasts": frozen_count,
        "fixtures": [{
            "match_id": match, "status": "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY",
            "research_archive": archive.name,
            "manifest_sha256": hash_file(archive / "manifest.json"),
        }],
    })
    digest = hash_file(frozen)
    write(batch / "local_pipeline_result.json", {
        "status": "RESEARCH_FREEZE_ARCHIVED_NOT_PRODUCTION",
        "production_ready": False,
        "stages": {
            "research_freeze": {"output_sha256": digest if valid else "f"*64}
        },
    })
    return batch, digest


class MockPostmatch:
    def __init__(self, *, unresolved=0, fail=False, official=False,
                 production=False, bad_source=False, bad_score=False,
                 switched_probabilities=False):
        self.calls = []
        self.unresolved = unresolved
        self.fail = fail
        self.official = official
        self.production = production
        self.bad_source = bad_source
        self.bad_score = bad_score
        self.switched_probabilities = switched_probabilities

    def __call__(self, args, *, cwd):
        self.calls.append(args)
        if self.fail:
            return SimpleNamespace(returncode=2, stderr="original ESPN bytes unavailable")
        output = Path(args[args.index("--output-dir")+1])
        frozen_root = Path(args[args.index("--freeze-root")+1])
        index = frozen_root / "frozen_research_index.json"
        frozen = json.loads(index.read_bytes())
        mid = frozen["fixtures"][0]["match_id"]
        state = ("POSTMATCH_EVIDENCE_PENDING" if self.unresolved
                 else "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY")
        row = {"match_id": mid, "status": state}
        if not self.unresolved:
            capture = output / "captures/espn-scoreboard-mock"
            body = capture / "response.bin"
            body.parent.mkdir(parents=True)
            body.write_bytes(b'{"events":[{"id":"original-mock-byte-source"}]}')
            receipt = capture / "receipt.json"
            write(receipt, {
                "status": "RAW_CAPTURE_ONLY", "http_status": 200,
                "body_file": "response.bin", "body_bytes": body.stat().st_size,
                "body_sha256": hash_file(body),
            })
            original_p = json.loads((
                frozen_root / "freezes" / frozen["fixtures"][0]["research_archive"]
                / "prediction.json").read_bytes())["research_forecast"]["probabilities"]
            p = ({"H": 0.2, "D": 0.3, "A": 0.5}
                 if self.switched_probabilities else original_p)
            row.update({
                "raw_capture_directory": "espn-scoreboard-mock",
                "raw_espn_body_sha256": ("f"*64 if self.bad_source
                                        else hash_file(body)),
                "raw_capture_receipt_sha256": hash_file(receipt),
                "frozen_manifest_sha256": hash_file(
                    frozen_root / "freezes" / frozen["fixtures"][0]["research_archive"] / "manifest.json"),
                "source_adapter": "espn-scoreboard-regulation-full-time-v1",
                "original_json_m100_release_gate_binding": False,
                "source_identity_authenticated": False,
                "source_clock_authenticated": False,
                "score": {
                    "actual_goals": {"home": 2, "away": 1},
                    "actual_direction": "H",
                    "frozen_probabilities": p,
                    "top_choice_correct": max("HDA", key=lambda side: p[side]) == "H",
                    "log_loss": (-math.log(max(p["H"], 1e-15))
                                 + (0.1 if self.bad_score else 0)),
                    "multiclass_brier": sum((p[k] - (k == "H")) ** 2 for k in "HDA"),
                },
            })
        write(output / "research_postmatch_review.json", {
            "frozen_index_sha256": hash_file(index),
            "status": "REAL_ESPN_POSTMATCH_RESEARCH_NOT_PRODUCTION",
            "total_frozen": 1,
            "research_scored": 1-self.unresolved,
            "unresolved_frozen": self.unresolved,
            "fixtures": [row],
            "status_counts": {state: 1},
            "all_frozen_matches_scored": not bool(self.unresolved),
            "descriptive_metrics_only_if_complete": (
                None if self.unresolved else {
                    "cases": 1, "independent_untouched_holdout": False
                }),
            "production_ready": self.production,
            "official_m100_scored": 1 if self.official else 0,
            "official_m100_release_gate_changed": False,
            "independent_untouched_holdout_verified": False,
        })
        return SimpleNamespace(returncode=0, stderr="")


class WindowsPostmatchTests(unittest.TestCase):
    def test_one_frozen_batch_original_binder_contract_never_opens_release(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            _, digest = prior_run(evidence, "m100-first")
            fake = MockPostmatch()
            result = collect_reviews(
                evidence, Path(root) / "reviews", runner=fake,
                now_fn=lambda: NOW)
            self.assertEqual(result["processed_frozen_run_indices"], 1)
            self.assertTrue(result["all_processed_runs_fully_reviewed"])
            self.assertFalse(result["aggregate_predictive_accuracy_calculated"])
            self.assertFalse(result["production_ready"])
            self.assertEqual(result["official_m100_scored"], 0)
            self.assertEqual(result["per_batch_reviews"][0]["frozen_index_sha256"], digest)
            self.assertEqual(result["per_batch_reviews"][0]["reported_research_scored"], 1)
            saved = json.loads(
                (Path(root) / "reviews/windows_postmatch_review_manifest.json").read_text())
            self.assertEqual(saved, result)

    def test_same_frozen_index_in_two_runs_is_not_double_counted(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-first")
            prior_run(evidence, "m100-second")
            fake = MockPostmatch()
            result = collect_reviews(evidence, Path(root) / "review", runner=fake,
                                     now_fn=lambda: NOW)
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(result["processed_frozen_run_indices"], 1)
            self.assertEqual(result["rejected_or_duplicate_run_indices"][0]["reason"],
                             "duplicate_exact_frozen_index_sha256")
            self.assertFalse(result["unique_fixture_earliest_owner_deduplication_performed"])

    def test_corrupted_local_freeze_digest_refuses_to_score(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-tampered", valid=False)
            fake = MockPostmatch()
            result = collect_reviews(evidence, Path(root) / "review", runner=fake,
                                     now_fn=lambda: NOW)
            self.assertEqual(fake.calls, [])
            self.assertEqual(result["status"], "NO_ELIGIBLE_FROZEN_RESEARCH_SOURCE_BATCHES")
            self.assertIn("invalid_source_frozen_run",
                          result["rejected_or_duplicate_run_indices"][0]["reason"])

    def test_missing_original_source_stays_unresolved_without_loss_grade(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-first")
            result = collect_reviews(
                evidence, Path(root) / "review",
                runner=MockPostmatch(unresolved=1), now_fn=lambda: NOW)
            self.assertFalse(result["all_processed_runs_fully_reviewed"])
            self.assertEqual(result["per_batch_reviews"][0]["reported_unresolved"], 1)
            self.assertEqual(result["per_batch_reviews"][0]["status"],
                             "SOURCE_BOUND_RESEARCH_REVIEW_INCOMPLETE")
            self.assertFalse(result["aggregate_predictive_accuracy_calculated"])

    def test_scoreboard_body_mutation_is_not_accepted_as_a_scored_result(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-first")
            x = collect_reviews(evidence, Path(root) / "review",
                                runner=MockPostmatch(bad_source=True),
                                now_fn=lambda: NOW)
            self.assertEqual(x["per_batch_reviews"][0]["status"],
                             "POSTMATCH_SOURCE_REPLAY_FAILED_OR_PENDING")
            self.assertIn("original_scoreboard_raw_evidence_missing_or_altered",
                          x["per_batch_reviews"][0]["failure_context"])
            self.assertFalse(x["all_processed_runs_fully_reviewed"])

    def test_six_decimal_archived_rounding_does_not_reject_real_frozen_triplet(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-rounded",
                      frozen_probabilities={
                          "H": 0.333333, "D": 0.333333, "A": 0.333333
                      })
            result = collect_reviews(
                evidence, Path(root) / "review",
                runner=MockPostmatch(), now_fn=lambda: NOW)
            self.assertEqual(
                result["per_batch_reviews"][0]["status"],
                "SOURCE_BOUND_RESEARCH_REVIEW_COMPLETE_UNCALIBRATED")
            self.assertTrue(result["all_eligible_distinct_runs_fully_reviewed"])
            self.assertFalse(result["aggregate_predictive_accuracy_calculated"])
            self.assertFalse(result["production_ready"])

    def test_postmatch_cannot_replace_original_frozen_probabilities(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-first")
            report = collect_reviews(
                evidence, Path(root) / "review",
                runner=MockPostmatch(switched_probabilities=True),
                now_fn=lambda: NOW)
            entry = report["per_batch_reviews"][0]
            self.assertEqual(entry["status"], "POSTMATCH_SOURCE_REPLAY_FAILED_OR_PENDING")
            self.assertIn("postmatch_probabilities_disagree_with_original_frozen_prediction",
                          entry["failure_context"])
            self.assertFalse(report["all_eligible_distinct_runs_fully_reviewed"])

    def test_falsified_logloss_is_recomputed_and_rejected(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-first")
            x = collect_reviews(evidence, Path(root) / "review",
                                runner=MockPostmatch(bad_score=True),
                                now_fn=lambda: NOW)
            self.assertEqual(x["per_batch_reviews"][0]["status"],
                             "POSTMATCH_SOURCE_REPLAY_FAILED_OR_PENDING")
            self.assertIn("postmatch_proper_scores_disagree_with_frozen_probabilities",
                          x["per_batch_reviews"][0]["failure_context"])

    def test_bad_official_release_claim_rejected_even_if_adapter_returns_zero(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-first")
            result = collect_reviews(
                evidence, Path(root) / "review",
                runner=MockPostmatch(official=True), now_fn=lambda: NOW)
            self.assertEqual(result["per_batch_reviews"][0]["status"],
                             "POSTMATCH_SOURCE_REPLAY_FAILED_OR_PENDING")
            self.assertFalse(result["all_processed_runs_fully_reviewed"])
            self.assertFalse(result["production_ready"])

    def test_failure_and_truncated_batches_do_not_claim_complete_reviews(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            prior_run(evidence, "m100-first", match="espn:eng.1:1")
            prior_run(evidence, "m100-second", match="espn:eng.1:2")
            fake = MockPostmatch(fail=True)
            result = collect_reviews(
                evidence, Path(root) / "review",
                runner=fake, max_batches=1, now_fn=lambda: NOW)
            self.assertEqual(result["eligible_distinct_frozen_run_indices"], 2)
            self.assertEqual(result["unprocessed_due_to_batch_limit"], 1)
            self.assertFalse(result["all_processed_runs_fully_reviewed"])
            self.assertEqual(result["per_batch_reviews"][0]["subprocess_exit_code"], 2)

    def test_reject_reusing_existing_output_directory(self):
        with TemporaryDirectory() as root:
            evidence = Path(root) / "evidence"
            evidence.mkdir()
            out = Path(root) / "review"
            out.mkdir()
            with self.assertRaisesRegex(ValueError, "new output root"):
                collect_reviews(evidence, out, runner=MockPostmatch(),
                                now_fn=lambda: NOW)


if __name__ == "__main__":
    unittest.main()
