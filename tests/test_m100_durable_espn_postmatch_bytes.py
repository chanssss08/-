"""Durable byte-exact source archive regression for earliest M100 frozen scores.

Synthetic ESPN response is NEVER a real publisher authentication or a real
accuracy result. Tests prove durable gzip text roundtrips, match identity,
no later-score substitution, SHA tamper guards and production closure.
"""
import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import extract_espn_outcome
from scripts.m100_first_confirmed_outcome_ledger import (
    blank, merge as first_merge,
)
from scripts.m100_durable_espn_postmatch_bytes import (
    initialized, _check_index, _find_original_capture,
    body_path, decode_blob, digest, encoded_blob, ingest, receipt_path, main
)
from test_m100_forward_postmatch_review import (
    FutureClock, prepare, fake_capture, run_review,
)
from test_m100_unique_forward_cohort import reg

RID = "39982369730"
WORKFLOW_ID = "40158410733"
ROOT = Path(__file__).resolve().parents[1]


def observed_context(root):
    base = Path(root)
    orig = prepare(base)
    idx_raw = (orig / "frozen_research_index.json").read_bytes()
    idx = json.loads(idx_raw)
    mid = next(x["match_id"] for x in idx["fixtures"] if x.get("real_forecast_frozen"))
    reg_data = reg()
    owner = copy.deepcopy(reg_data["runs"][0])
    owner["run_id"] = RID
    owner["frozen_match_ids"] = [mid]
    owner["frozen_match_count"] = 1
    owner["index_sha256"] = digest(idx_raw)
    reg_data["runs"] = [owner]
    owner_root = base / "downloaded" / RID
    shutil.copytree(orig, owner_root)
    captured = base / "postmatch" / RID
    captured.mkdir(parents=True)
    def with_provider(url, output_root, *, provider_id, upstream_group, timeout, max_bytes):
        fn = fake_capture()
        folder, receipt = fn(url, output_root, provider_id=provider_id,
                             upstream_group=upstream_group, timeout=timeout,
                             max_bytes=max_bytes)
        receipt["provider_id"] = provider_id
        receipt["production_ready"] = False
        (folder / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        return folder, receipt

    review = run_review(owner_root, captured / "captures", capture_fn=with_provider)
    assert review["research_scored"] == 1, review["fixtures"]
    review_raw = json.dumps(review, indent=2, ensure_ascii=False).encode("utf-8")
    first, _ = first_merge(
        reg_data, blank(), {RID: (review, review_raw)},
        current_postmatch_run_id=WORKFLOW_ID)
    return reg_data, first, mid, base / "downloaded", base / "postmatch", base / "prior"


class DurableOriginalEspnPostmatchTests(unittest.TestCase):
    def test_roundtrip_exact_source_and_receipt_bytes_saved_and_audited(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            archive = Path(tmp) / "source"
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                index, audit = ingest(registry, first, initialized(),
                                      frozen_root=frozen, current_root=current,
                                      prior_root=prior, archive_root=archive)
            self.assertEqual(audit["retained_first_score_raw_cases"], 1)
            self.assertEqual(audit["new_durable_original_scoreboard_cases"], 1)
            self.assertTrue(audit["complete_for_all_first_references"])
            self.assertFalse(audit["production_ready"])
            case = index["cases"][0]
            expected_dir = next((current / RID / "captures").iterdir())
            body, receipt = next(
                (p/"response.bin",p/"receipt.json") for p in
                (current/RID/"captures").iterdir()
                if digest((p/"response.bin").read_bytes()) == case["body_sha256"])
            self.assertEqual(
                decode_blob(body_path(archive, case["body_sha256"]),
                            limit=2_000_000, expected=case["body_sha256"]),
                body.read_bytes())
            self.assertEqual(
                decode_blob(receipt_path(archive, case["receipt_sha256"]),
                            limit=20_000, expected=case["receipt_sha256"]),
                receipt.read_bytes())
            self.assertFalse(index["publisher_identity_authenticated"])
            self.assertEqual(mid, case["match_id"])

    def test_existing_verified_archive_is_not_rewritten_by_later_rechecks(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            archive = Path(tmp) / "source"
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                old, _ = ingest(registry, first, initialized(), frozen_root=frozen,
                                current_root=current, prior_root=prior, archive_root=archive)
                new, report = ingest(registry, first, old, frozen_root=frozen,
                                     current_root=Path(tmp)/"no_snapshots",
                                     prior_root=prior, archive_root=archive)
            self.assertEqual(new, old)
            self.assertEqual(report["new_durable_original_scoreboard_cases"], 0)
            self.assertTrue(report["complete_for_all_first_references"])

    def test_missing_raw_source_is_reported_not_imputed_by_existing_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            index, report = ingest(registry, first, initialized(), frozen_root=frozen,
                                   current_root=Path(tmp)/"none",
                                   prior_root=prior, archive_root=Path(tmp)/"archive")
            self.assertEqual(index["cases"], [])
            self.assertEqual(report["first_score_cases_without_durable_original_bytes"], 1)
            self.assertEqual(report["original_capture_unavailable_fixture_ids"], [mid])
            self.assertFalse(report["complete_for_all_first_references"])

    def test_exact_first_provider_body_and_receipt_hash_both_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            scored_receipt_sha = first["cases"][0]["first_captured_receipt_sha256"]
            folder = next(p for p in (current / RID / "captures").iterdir()
                          if digest((p / "receipt.json").read_bytes()) == scored_receipt_sha)
            (folder / "receipt.json").write_bytes(b'{"different":"receipt"}')
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                index, report = ingest(registry, first, initialized(), frozen_root=frozen,
                                       current_root=current, prior_root=prior,
                                       archive_root=Path(tmp)/"archive")
            self.assertEqual(index["cases"], [])
            self.assertIn(mid, report["original_capture_unavailable_fixture_ids"])

    def test_tampered_gzip_bytes_rejected_by_independent_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            archive = Path(tmp) / "source"
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                index, _ = ingest(registry, first, initialized(), frozen_root=frozen,
                                  current_root=current, prior_root=prior, archive_root=archive)
            bodyfile = body_path(archive,index["cases"][0]["body_sha256"])
            bodyfile.write_text("WRONG\n",encoding="ascii")
            with self.assertRaises(ValueError):
                _check_index(index, first, archive)

    def test_archived_reference_sha_does_not_survive_registry_case_rebinding(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            archive=Path(tmp)/"proof"
            with patch.object(extract_espn_outcome, "datetime", FutureClock):
                index, _ = ingest(registry, first, initialized(), frozen_root=frozen,
                                  current_root=current, prior_root=prior, archive_root=archive)
            index["cases"][0]["first_reference_sha256"]="a"*64
            with self.assertRaisesRegex(ValueError,"not_bound_to_first"):
                _check_index(index,first,archive)

    def test_first_immutable_frozen_index_mismatch_blocks_archive_ingest(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            p=frozen/RID/"frozen_research_index.json"
            p.write_bytes(p.read_bytes()+b"\n")
            with self.assertRaisesRegex(ValueError,"original_frozen_run_index_sha_disagrees"):
                ingest(registry,first,initialized(),frozen_root=frozen,
                       current_root=current,prior_root=prior,archive_root=Path(tmp)/"raw")

    def test_conflicting_original_90min_score_never_archived(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            first["cases"][0]["actual_goals"]["home"]=6
            with self.assertRaises(ValueError):
                ingest(registry,first,initialized(),frozen_root=frozen,
                       current_root=current,prior_root=prior,archive_root=Path(tmp)/"raw")

    def test_archive_cannot_claim_publisher_or_production_authentication(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            for field in ("publisher_identity_authenticated","publisher_clock_attested",
                          "source_independence_verified","production_ready",
                          "official_m100_accuracy_authorized"):
                changed=initialized()
                changed[field]=True
                with self.subTest(field=field),self.assertRaisesRegex(ValueError,"archive_policy"):
                    _check_index(changed,first,Path(tmp))

    def test_deterministic_gzip_encoding_and_bomb_guard(self):
        example=b'{"fixture":"home vs away"}'
        self.assertEqual(encoded_blob(example),encoded_blob(example))
        with tempfile.TemporaryDirectory() as tmp:
            sha=digest(example)
            p=body_path(tmp,sha)
            p.parent.mkdir(parents=True)
            p.write_bytes(encoded_blob(example))
            self.assertEqual(decode_blob(p,limit=100,expected=sha),example)
            with self.assertRaisesRegex(ValueError,"oversized"):
                decode_blob(p,limit=10,expected=sha)

    def test_live_committed_original_source_archive_is_complete_and_nonproduction(self):
        first=json.loads((ROOT/"data/matches/m100_forward_first_confirmed_scores.json").read_bytes())
        initial=json.loads((ROOT/"data/matches/m100_durable_espn_source_index.json").read_bytes())
        archive=ROOT/"data/matches/m100_espn_original_postmatch"
        report=_check_index(initial,first,archive)
        self.assertEqual(report["first_score_references"],15)
        self.assertEqual(report["retained_first_score_raw_cases"],15)
        self.assertEqual(report["first_score_cases_without_durable_original_bytes"],0)
        self.assertTrue(report["complete_for_all_first_references"])
        self.assertEqual(len(list((archive/"response").glob("*.gz.b64"))),7)
        self.assertEqual(len(list((archive/"receipt").glob("*.gz.b64"))),7)
        self.assertFalse(report["production_ready"])
        self.assertFalse(report["upstream_publisher_time_authenticated"])

    def test_cli_rejects_output_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, first, mid, frozen, current, prior = observed_context(tmp)
            root=Path(tmp)
            (root/"registry.json").write_text(json.dumps(registry))
            (root/"ledger.json").write_text(json.dumps(first))
            (root/"existing.json").write_text(json.dumps(initialized()))
            (root/"nooverwrite.json").write_text("historic")
            result=main(["--registry",str(root/"registry.json"),
                         "--ledger",str(root/"ledger.json"),
                         "--existing",str(root/"existing.json"),
                         "--archive-root",str(root/"archive"),
                         "--frozen-root",str(frozen),
                         "--current-root",str(current),"--prior-root",str(prior),
                         "--output",str(root/"nooverwrite.json"),
                         "--audit-output",str(root/"audit.json")])
            self.assertEqual(result,2)
            self.assertEqual((root/"nooverwrite.json").read_text(),"historic")


    def test_workflow_writes_real_newline_delimiters_for_recovery_run_ids(self):
        workflow = (ROOT / ".github/workflows/m100-forward-postmatch.yml").read_text()
        self.assertIn("chr(10).join(selected)", workflow)
        self.assertIn('while IFS= read -r run_id || [ -n "$run_id" ]; do', workflow)
        self.assertIn("complete_for_all_first_references", workflow)
        self.assertIn("durable ESPN source archive incomplete", workflow)
        self.assertNotIn(r"''.join(v+'\\n' for v in runids[:30])", workflow)


if __name__ == "__main__":
    unittest.main()
