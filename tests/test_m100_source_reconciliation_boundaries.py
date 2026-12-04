"""M100 source-reconciliation regression tests for provenance and conflicts."""
import unittest
from source_reconciliation import reconcile_claims, claim_sha256


MATCH = "fixture-1"
CUTOFF = "2026-10-24T10:00:00Z"


def claim(field, value, provider, group, observed="2026-10-24T09:55:00Z",
          retrieved="2026-10-24T09:56:00Z", match_id=MATCH):
    return {
        "match_id": match_id, "field": field, "value": value,
        "value_sha256": claim_sha256(value),
        "provider_id": provider, "upstream_group": group,
        "source_pointer": "/fixture/value",
        "source_url": "https://example.org/fixture",
        "source_body_sha256": "a" * 64,
        "observed_at_utc": observed, "retrieved_at_utc": retrieved,
    }


def fixture_claims(home="home-id", away="away-id"):
    rows = []
    for field, value in (
        ("competition_id", "league-id"),
        ("home_team_id", home),
        ("away_team_id", away),
        ("kickoff_utc", "2026-10-24T12:00:00Z"),
    ):
        rows.extend([
            claim(field, value, "provider-a", "upstream-a"),
            claim(field, value, "provider-b", "upstream-b"),
        ])
    return rows


class SourceReconciliationBoundaryTests(unittest.TestCase):
    def run_audit(self, rows):
        return reconcile_claims(rows, match_id=MATCH, analysis_at_utc=CUTOFF)

    def test_consistent_fixture_declarations_never_claim_authentication(self):
        result = self.run_audit(fixture_claims())
        self.assertTrue(result["declared_fixture_consensus"])
        self.assertEqual(result["status"], "CONSISTENT_DECLARATIONS_NOT_AUTHENTICATED")
        self.assertFalse(result["external_provenance_authenticated"])
        self.assertFalse(result["upstream_independence_verified"])
        self.assertFalse(result["production_ready"])

    def test_conflicting_team_identity_blocks_fixture_consensus(self):
        rows = fixture_claims()
        rows[5] = claim("away_team_id", "wrong-away-id", "provider-b", "upstream-b")
        result = self.run_audit(rows)
        self.assertFalse(result["declared_fixture_consensus"])
        self.assertEqual(result["status"], "SOURCE_CONFLICT")
        self.assertTrue(any(item["status"] == "CONFLICT"
                            for item in result["fields"].values()))

    def test_late_or_stale_claim_is_rejected(self):
        rows = fixture_claims()
        rows[0] = claim("competition_id", "league-id", "provider-a", "upstream-a",
                        observed="2026-10-24T10:00:01Z",
                        retrieved="2026-10-24T10:00:02Z")
        result = self.run_audit(rows)
        self.assertFalse(result["declared_fixture_consensus"])
        self.assertTrue(result["rejected_claims"])

    def test_one_provider_cannot_claim_multiple_upstream_groups(self):
        rows = fixture_claims()
        rows.append(claim("competition_id", "league-id", "provider-a", "upstream-c",
                          observed="2026-10-24T09:57:00Z",
                          retrieved="2026-10-24T09:58:00Z"))
        result = self.run_audit(rows)
        self.assertFalse(result["declared_fixture_consensus"])
        self.assertTrue(any("multiple_upstream_groups" in issue
                            for issue in result["issues"]))

    def test_wrong_match_id_is_rejected(self):
        rows = fixture_claims()
        rows.append(claim("home_team_id", "home-id", "provider-c", "upstream-c",
                          match_id="other-fixture"))
        result = self.run_audit(rows)
        self.assertFalse(result["declared_fixture_consensus"])
        self.assertTrue(result["rejected_claims"])

    def test_hash_mismatch_is_rejected(self):
        rows = fixture_claims()
        rows[0]["value_sha256"] = "0" * 64
        result = self.run_audit(rows)
        self.assertFalse(result["declared_fixture_consensus"])
        self.assertTrue(result["rejected_claims"])


if __name__ == "__main__":
    unittest.main()
