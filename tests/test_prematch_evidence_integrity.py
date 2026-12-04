import hashlib
import unittest

from prematch_evidence_integrity import (
    audit_archived_evidence, audit_bound_frozen_batch,
)

RAW = b'{"fixture_id":"f1","home_xg":1.25,"away_xg":0.75}'
DIGEST = hashlib.sha256(RAW).hexdigest()
KICKOFF = "2026-10-23T00:45:00+08:00"
FREEZE = "2026-10-22T20:00:00+08:00"
FINAL = "2026-10-24T00:00:00Z"


def claim(**changes):
    row = {
        "capture_id": "cap-home-xg", "match_id": "f1",
        "provider_id": "provider-A", "upstream_group": "upstream-A",
        "source_url": "https://example.org/match/f1.json",
        "source_body_sha256": DIGEST,
        "observed_at_utc": "2026-10-22T19:10:00+08:00",
        "retrieved_at_utc": "2026-10-22T19:20:00+08:00",
        "archived_at_utc": "2026-10-22T19:30:00+08:00",
        "fixture_id_pointer": "/fixture_id",
        "json_pointer": "/home_xg", "expected_value": 1.25,
    }
    row.update(changes)
    return row


def audit(captures=None, raw=None, **kwargs):
    return audit_archived_evidence(
        [claim()] if captures is None else captures,
        raw_bodies={"cap-home-xg": RAW} if raw is None else raw,
        match_id="f1", kickoff_utc=KICKOFF,
        analysis_at_utc=FREEZE, **kwargs)


def frozen(**changes):
    row = {
        "match_id": "f1", "kickoff_utc": KICKOFF,
        "frozen_at_utc": FREEZE,
        "source_verified_at_utc": "2026-10-22T19:35:00+08:00",
        "source_body_sha256": DIGEST,
        "prediction": {"direction": "H"}, "actual": "H",
    }
    row.update(changes)
    return row


def archives(captures=None, body=None):
    return {"f1": {
        "captures": [claim()] if captures is None else captures,
        "raw_bodies": {"cap-home-xg": RAW if body is None else body},
    }}


class EvidenceIntegrityAuditTests(unittest.TestCase):
    def test_byte_bound_but_not_source_authenticated(self):
        x = audit()
        self.assertEqual(x["status"], "ARCHIVED_BYTES_BOUND_UNAUTHENTICATED")
        self.assertTrue(x["eligible"])
        self.assertFalse(x["production_ready"])
        self.assertFalse(x["timestamp_authenticated"])
        self.assertFalse(x["source_authenticated"])

    def test_hash_mismatch_rejected(self):
        x = audit(raw={"cap-home-xg": b'{"home_xg":1.25}'})
        self.assertEqual(x["status"], "BLOCKED")
        self.assertFalse(x["eligible"])

    def test_claim_value_mismatch_rejected(self):
        self.assertEqual(audit(captures=[claim(expected_value=2.25)])["status"], "BLOCKED")

    def test_json_pointer_missing_rejected(self):
        self.assertEqual(audit(captures=[claim(json_pointer="/fake")])["status"], "BLOCKED")

    def test_duplicate_capture_rejected(self):
        self.assertEqual(audit(captures=[claim(), claim()])["status"], "BLOCKED")

    def test_future_retrieval_rejected(self):
        self.assertEqual(audit(captures=[claim(retrieved_at_utc="2026-10-22T21:00:00+08:00")])["status"], "BLOCKED")

    def test_future_archive_rejected(self):
        self.assertEqual(audit(captures=[claim(archived_at_utc="2026-10-22T21:00:00+08:00")])["status"], "BLOCKED")

    def test_stale_capture_rejected(self):
        self.assertEqual(audit(max_age_seconds=60)["status"], "BLOCKED")

    def test_http_source_rejected(self):
        self.assertEqual(audit(captures=[claim(source_url="http://example.org/source")])["status"], "BLOCKED")

    def test_mismatched_fixture_rejected(self):
        self.assertEqual(audit(captures=[claim(match_id="unrelated")])["status"], "BLOCKED")

    def test_requires_exact_bytes_not_a_declaration(self):
        self.assertEqual(audit(raw={"cap-home-xg": RAW.decode("utf-8")})["status"], "BLOCKED")

    def test_duplicate_keys_in_json_rejected(self):
        raw = b'{"home_xg":1.25,"home_xg":1.25}'
        x = audit(captures=[claim(source_body_sha256=hashlib.sha256(raw).hexdigest())],
                  raw={"cap-home-xg": raw})
        self.assertEqual(x["status"], "BLOCKED")

    def test_nested_json_pointer(self):
        raw = b'{"fixture_id":"f1","matches":[{"metrics":{"home/xg":1.25}}]}'
        x = audit(captures=[claim(source_body_sha256=hashlib.sha256(raw).hexdigest(),
                                  json_pointer="/matches/0/metrics/home~1xg")],
                  raw={"cap-home-xg": raw})
        self.assertTrue(x["eligible"])

    def test_raw_fixture_mismatch_rejected(self):
        wrong = b'{"fixture_id":"other","home_xg":1.25}'
        x = audit(captures=[claim(source_body_sha256=hashlib.sha256(wrong).hexdigest())],
                  raw={"cap-home-xg": wrong})
        self.assertEqual(x["status"], "BLOCKED")

    def test_missing_fixture_pointer_rejected(self):
        self.assertEqual(audit(captures=[claim(fixture_id_pointer=None)])["status"], "BLOCKED")

    def test_invalid_pointer_escape_rejected(self):
        self.assertEqual(audit(captures=[claim(json_pointer="/x~2y")])["status"], "BLOCKED")

    def test_bound_batch_is_research_only(self):
        x = audit_bound_frozen_batch([frozen()], archives_by_match=archives(),
                                     cutoff_utc=FINAL)
        self.assertEqual(x["status"], "BYTE_BOUND_UNVERIFIED_RESEARCH_SCORE")
        self.assertEqual(x["accuracy"], 1.0)
        self.assertFalse(x["production_ready"])
        self.assertFalse(x["timestamp_authenticated"])

    def test_batch_cannot_score_missing_evidence(self):
        x = audit_bound_frozen_batch([frozen()], archives_by_match={},
                                     cutoff_utc=FINAL)
        self.assertEqual(x["status"], "BLOCKED")
        self.assertIsNone(x["accuracy"])

    def test_batch_cannot_score_unbound_source(self):
        x = audit_bound_frozen_batch([frozen(source_body_sha256="a" * 64)],
                                     archives_by_match=archives(), cutoff_utc=FINAL)
        self.assertEqual(x["status"], "BLOCKED")

    def test_batch_cannot_select_one_of_two_versions(self):
        x = audit_bound_frozen_batch([frozen(), frozen(prediction={"direction": "A"})],
                                     archives_by_match=archives(), cutoff_utc=FINAL)
        self.assertEqual(x["status"], "BLOCKED")

    def test_batch_rejects_post_kickoff_prediction(self):
        x = audit_bound_frozen_batch([frozen(frozen_at_utc="2026-10-23T01:00:00+08:00")],
                                     archives_by_match=archives(), cutoff_utc=FINAL)
        self.assertEqual(x["status"], "BLOCKED")

    def test_batch_rejects_result_leakage(self):
        x = audit_bound_frozen_batch([frozen(prediction={"direction": "H", "actual": "H"})],
                                     archives_by_match=archives(), cutoff_utc=FINAL)
        self.assertEqual(x["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
