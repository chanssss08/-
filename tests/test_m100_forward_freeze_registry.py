"""An append-only GitHub run ledger must never replace old research freezes."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.m100_forward_freeze_registry import append, make_entry, main


def report(run="39982369730", frozen=2):
    return {
        "github_run_id": run,
        "status": "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION",
        "production_ready": False,
        "m100_release_gate_remains_closed": True,
        "predeclared_untouched_cohort": False,
        "auto_scored_matches": 0,
        "analysis_run_started_at_utc": "2026-10-23T15:55:24Z",
        "frozen_research_forecasts": frozen,
        "fixtures": [{"match_id": f"espn:eng.1:{x}",
                      "status": "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY",
                      "real_forecast_frozen": True}
                     for x in range(frozen)]
    }


class RegistryTests(unittest.TestCase):
    def test_append_preserves_previous_run_and_no_production_claim(self):
        one = report()
        two = report("39999999999", 1)
        registry = append(None, one, raw_bytes=json.dumps(one).encode())
        later = append(registry, two, raw_bytes=json.dumps(two).encode())
        self.assertEqual([v["run_id"] for v in later["runs"]],
                         ["39982369730", "39999999999"])
        self.assertEqual(later["runs"][0]["frozen_match_count"], 2)
        self.assertFalse(later["production_ready"])
        self.assertTrue(all(not x["production_ready"] for x in later["runs"]))
        self.assertEqual(later["runs"][0]["index_sha256"],
                         hashlib.sha256(json.dumps(one).encode()).hexdigest())

    def test_duplicate_same_run_idempotent_no_extra_scored_matches(self):
        old = report()
        rows = append(None, old, raw_bytes=json.dumps(old).encode())
        before = copy.deepcopy(rows)
        updated = append(rows, old, raw_bytes=json.dumps(old).encode())
        self.assertEqual(updated, before)
        self.assertEqual(len(updated["runs"]), 1)

    def test_duplicate_run_with_different_index_bytes_is_fatal(self):
        old = report()
        one = append(None, old, raw_bytes=b"original")
        with self.assertRaisesRegex(ValueError, "changed_index_bytes"):
            append(one, old, raw_bytes=b"modified")

    def test_existing_run_cannot_change_fixture_cohort(self):
        one = append(None, report())
        alternate = report(frozen=1)
        with self.assertRaisesRegex(ValueError, "changed_frozen_cohort"):
            append(one, alternate)

    def test_zero_frozen_archive_allowed_but_not_claimed_scored(self):
        one = append(None, report(frozen=0))
        self.assertEqual(one["runs"][0]["frozen_match_count"], 0)
        self.assertEqual(one["runs"][0]["frozen_match_ids"], [])

    def test_invalid_production_and_scoring_claims_fail_closed(self):
        for key, value in (("production_ready", True),
                           ("m100_release_gate_remains_closed", False),
                           ("predeclared_untouched_cohort", True),
                           ("auto_scored_matches", 1),
                           ("status", "PRODUCTION_GATE_OPEN")):
            bad = report()
            bad[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                make_entry(bad)

    def test_duplicate_fixture_id_cannot_be_registered(self):
        bad = report()
        bad["fixtures"][1]["match_id"] = bad["fixtures"][0]["match_id"]
        with self.assertRaises(ValueError):
            append(None, bad)

    def test_cannot_invent_count_of_frozen_predictions(self):
        bad = report()
        bad["frozen_research_forecasts"] = 99
        with self.assertRaises(ValueError):
            append(None, bad)

    def test_utc_time_required(self):
        bad = report()
        bad["analysis_run_started_at_utc"] = "2026-10-23T15:55:24"
        with self.assertRaises(ValueError):
            append(None, bad)

    def test_cli_migrates_previous_forward_index_then_new_run(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            previous = root / "previous.json"
            newer = root / "next.json"
            registry = root / "registry.json"
            previous.write_text(json.dumps(report()))
            newer.write_text(json.dumps(report("39999999999", 1)))
            self.assertEqual(main(["--registry", str(registry),
                                   "--report", str(newer),
                                   "--previous-report", str(previous)]), 0)
            data = json.loads(registry.read_text())
            self.assertEqual(len(data["runs"]), 2)
            self.assertEqual(data["runs"][0]["run_id"], "39982369730")

    def test_malformed_existing_registry_rejected_without_overwrite(self):
        valid = append(None, report())
        valid["runs"].append(copy.deepcopy(valid["runs"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate_existing_run_ids"):
            append(valid, report("39999999999"))


if __name__ == "__main__":
    unittest.main()
