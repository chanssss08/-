"""Cold independent validation of archived ESPN results against first frozen inputs."""
import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import extract_espn_outcome
from scripts.m100_cold_revalidate_outcomes import verify, main
from scripts.m100_durable_espn_postmatch_bytes import (
    initialized, ingest as ingest_original_results, body_path, receipt_path,
    decode_blob, encoded_blob, BODY_MAX, RECEIPT_MAX, digest,
)
from scripts.m100_durable_frozen_forecast_archive import (
    empty_index, ingest as ingest_frozen_originals
)
from test_m100_durable_espn_postmatch_bytes import observed_context, ROOT
from scripts.m100_first_confirmed_outcome_ledger import sha as ledger_sha, _identity
from test_m100_forward_postmatch_review import FutureClock


def synthetic_case(root):
    registry, ledger, mid, frozen, current, prior = observed_context(root)
    source_root = Path(root) / "source"
    forecast_root = Path(root) / "forecast"
    with patch.object(extract_espn_outcome, "datetime", FutureClock):
        results, _ = ingest_original_results(
            registry, ledger, initialized(), frozen_root=frozen,
            current_root=current, prior_root=prior, archive_root=source_root)
    forecasts, _ = ingest_frozen_originals(
        registry, empty_index(), frozen_root=frozen, archive_root=forecast_root)
    return registry, ledger, results, forecasts, source_root, forecast_root


class ColdRevalidateOriginalOutcomesTests(unittest.TestCase):
    def test_retained_original_90min_result_reextracts_against_original_fixture(self):
        with tempfile.TemporaryDirectory() as root:
            args = synthetic_case(root)
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                report = verify(*args[:4], source_root=args[4], frozen_root=args[5])
            self.assertEqual(report["registered_distinct_fixtures"], 1)
            self.assertEqual(report["native_response_frozen_identity_and_score_verified"], 1)
            self.assertEqual(report["first_score_original_frozen_1x2_probabilities_rechecked"], 1)
            self.assertEqual(report["distinct_original_response_files"], 1)
            self.assertEqual(report["without_first_original_regulation_score"], 0)
            self.assertTrue(report["whole_cohort_outcomes_complete"])
            self.assertTrue(report["original_source_bytes_not_network_refetched"])
            self.assertFalse(report["external_provider_identity_authenticated"])
            self.assertFalse(report["official_accuracy_authorized"])
            self.assertFalse(report["production_ready"])

    def test_forged_postmatch_probability_digest_cannot_replace_original_prediction(self):
        # Rehash the first-score ledger AND source archive consistently.
        # The raw ESPN body and actual goals are unchanged, but the 1X2
        # probabilities are manufactured after kickoff. They must not score.
        with tempfile.TemporaryDirectory() as root:
            registry, ledger, sources, frozen, source_root, forecast_root = synthetic_case(root)
            bad_ledger = copy.deepcopy(ledger)
            bad_source = copy.deepcopy(sources)
            case = bad_ledger["cases"][0]
            original = case["original_frozen_probabilities"]
            probs = ({"H": .30, "D": .30, "A": .40}
                     if original != {"H": .30, "D": .30, "A": .40}
                     else {"H": .25, "D": .25, "A": .50})
            actual = case["actual_direction"]
            case["original_frozen_probabilities"] = probs
            case["first_recomputed_top_choice_correct"] = (
                max(probs, key=probs.get) == actual)
            case["first_recomputed_brier"] = sum(
                (probs[k] - (1.0 if k == actual else 0.0)) ** 2
                for k in ("H", "D", "A"))
            case["first_recomputed_log_loss"] = -math.log(probs[actual])
            case["first_source_fixture_and_outcome_fingerprint_sha256"] = ledger_sha(
                _identity(case))
            case["record_sha256"] = ledger_sha(
                {k: v for k, v in case.items() if k != "record_sha256"})
            bad_source["cases"][0]["first_reference_sha256"] = case["record_sha256"]
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                with self.assertRaisesRegex(
                        ValueError, "first_scored_probabilities_not_original_frozen_forecast"):
                    verify(registry, bad_ledger, bad_source, frozen,
                           source_root=source_root, frozen_root=forecast_root)

    def test_archived_native_body_corruption_fails_closed(self):
        with tempfile.TemporaryDirectory() as root:
            args = synthetic_case(root)
            reference = args[2]["cases"][0]
            p = body_path(args[4], reference["body_sha256"])
            p.write_bytes(b"tampered-native-provider-response")
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                with self.assertRaises(ValueError):
                    verify(*args[:4], source_root=args[4], frozen_root=args[5])

    def test_cross_case_frozen_run_binding_cannot_change(self):
        with tempfile.TemporaryDirectory() as root:
            args = synthetic_case(root)
            bad_ledger = copy.deepcopy(args[1])
            bad_ledger["cases"][0]["registered_index_sha256"] = "0" * 64
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                with self.assertRaises(ValueError):
                    verify(args[0], bad_ledger, args[2], args[3],
                           source_root=args[4], frozen_root=args[5])

    def test_rehashed_provider_score_conflict_is_caught_after_all_sha_checks(self):
        # Every SHA and receipt hash is rewritten consistently, while the
        # underlying ESPN provider score conflicts with the immutable goal.
        # Hash inventory alone would miss this semantic source substitution.
        with tempfile.TemporaryDirectory() as root:
            registry, ledger, sources, frozen, source_root, forecast_root = synthetic_case(root)
            altered_ledger = copy.deepcopy(ledger)
            altered_sources = copy.deepcopy(sources)
            row = altered_ledger["cases"][0]
            source_case = altered_sources["cases"][0]
            raw = decode_blob(body_path(source_root, source_case["body_sha256"]),
                              limit=BODY_MAX, expected=source_case["body_sha256"])
            payload = json.loads(raw)
            payload["events"][0]["competitions"][0]["competitors"][0]["score"] = "9"
            changed_body = json.dumps(payload).encode("utf-8")
            new_body_sha = digest(changed_body)
            receipt = json.loads(decode_blob(
                receipt_path(source_root, source_case["receipt_sha256"]),
                limit=RECEIPT_MAX, expected=source_case["receipt_sha256"]))
            receipt["body_sha256"] = new_body_sha
            receipt["body_bytes"] = len(changed_body)
            changed_receipt = json.dumps(receipt).encode("utf-8")
            new_receipt_sha = digest(changed_receipt)
            raw_path = body_path(source_root, new_body_sha)
            receipt_file = receipt_path(source_root, new_receipt_sha)
            raw_path.write_bytes(encoded_blob(changed_body))
            receipt_file.write_bytes(encoded_blob(changed_receipt))
            row["first_captured_original_espn_response_sha256"] = new_body_sha
            row["first_captured_receipt_sha256"] = new_receipt_sha
            row["record_sha256"] = ledger_sha(
                {k: v for k, v in row.items() if k != "record_sha256"})
            source_case["first_reference_sha256"] = row["record_sha256"]
            source_case["body_sha256"] = new_body_sha
            source_case["receipt_sha256"] = new_receipt_sha
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                with self.assertRaisesRegex(ValueError,
                                            "original_native_regulation_score_disagrees"):
                    verify(registry, altered_ledger, altered_sources, frozen,
                           source_root=source_root, frozen_root=forecast_root)

    def test_partial_native_archive_does_not_masquerade_as_complete(self):
        with tempfile.TemporaryDirectory() as root:
            args = synthetic_case(root)
            bad_source = copy.deepcopy(args[2])
            bad_source["cases"] = []
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                with self.assertRaisesRegex(ValueError, "complete_original_score"):
                    verify(args[0], args[1], bad_source, args[3],
                           source_root=args[4], frozen_root=args[5])

    def test_original_frozen_source_input_is_required(self):
        with tempfile.TemporaryDirectory() as root:
            args = synthetic_case(root)
            forecast = args[3]["cases"][0]
            path = args[5] / "input" / (forecast["original_frozen_input_sha256"] + ".gz.b64")
            path.unlink()
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                with self.assertRaises(ValueError):
                    verify(*args[:4], source_root=args[4], frozen_root=args[5])

    def test_archived_34_fixture_subset_retains_fifteen_cold_verifiable_results(self):
        folder = ROOT / "data/matches"
        paths = (
            "m100_forward_freeze_registry.json",
            "m100_forward_first_confirmed_scores.json",
            "m100_durable_espn_source_index.json",
            "m100_durable_frozen_forecasts_index.json",
        )
        docs = [json.loads((folder / path).read_bytes()) for path in paths]
        # Current registry includes later fixtures without original archived
        # forecasts. The full current cohort must remain blocked.
        with self.assertRaisesRegex(ValueError, "complete_original_score_and_forecast_archives_required"):
            verify(*docs, source_root=folder / "m100_espn_original_postmatch",
                   frozen_root=folder / "m100_durable_frozen_forecasts")
        archived_runs = {row["run_id"] for row in docs[3]["runs"]}
        docs[0] = {**docs[0], "runs": [row for row in docs[0]["runs"] if row["run_id"] in archived_runs]}
        report = verify(*docs,
                        source_root=folder / "m100_espn_original_postmatch",
                        frozen_root=folder / "m100_durable_frozen_forecasts")
        self.assertEqual(report["registered_distinct_fixtures"], 34)
        self.assertEqual(report["retained_first_original_score_cases"], 15)
        self.assertEqual(report["native_response_frozen_identity_and_score_verified"], 15)
        self.assertEqual(report["first_score_original_frozen_1x2_probabilities_rechecked"], 15)
        self.assertEqual(report["without_first_original_regulation_score"], 19)
        self.assertFalse(report["whole_cohort_outcomes_complete"])
        self.assertFalse(report["production_ready"])
        self.assertFalse(report["official_accuracy_authorized"])

    def test_real_pr_release_workflow_runs_cold_revalidation(self):
        workflow = (ROOT / ".github/workflows/m99_release_gate.yml").read_text()
        self.assertIn("scripts/m100_cold_revalidate_outcomes.py", workflow)
        self.assertIn("m100_cold_revalidated_outcomes_ci.json", workflow)
        postmatch = (ROOT / ".github/workflows/m100-forward-postmatch.yml").read_text()
        self.assertIn("scripts/m100_cold_revalidate_outcomes.py", postmatch)

    def test_cli_refuses_existing_output(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            output = p / "existing.json"
            output.write_text("do-not-overwrite")
            self.assertEqual(main([
                "--registry", str(p / "registry.json"),
                "--ledger", str(p / "ledger.json"),
                "--source-index", str(p / "score.json"),
                "--frozen-index", str(p / "freeze.json"),
                "--source-root", str(p),
                "--frozen-root", str(p),
                "--output", str(output),
            ]), 2)
            self.assertEqual(output.read_text(), "do-not-overwrite")


if __name__ == "__main__":
    unittest.main()
