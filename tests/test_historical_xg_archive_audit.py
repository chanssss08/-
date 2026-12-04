"""Historical xG archive evidence: no claimed source or timestamp authentication."""
import copy
import hashlib
import json
import unittest

from historical_xg_archive_audit import audit_historical_xg_archives
from m100_engine import analyze
from test_m100_engine import envelope


def with_archives():
    data = envelope()
    archives = {}
    for row in data["history"]:
        match_id = row["match_id"]
        raw = json.dumps({"fixture_id": match_id,
                          "home_xg": row["home_xg"],
                          "away_xg": row["away_xg"]},
                         sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        row["source_body_sha256"] = digest
        captures = []
        bodies = {}
        for field in ("home_xg", "away_xg"):
            capture_id = match_id + "-" + field
            captures.append({
                "capture_id": capture_id, "match_id": match_id,
                "measurement_field": field,
                "provider_id": "provider-A", "upstream_group": "upstream-A",
                "source_url": row["source_url"], "source_body_sha256": digest,
                "observed_at_utc": "2026-10-20T09:20:00Z",
                "retrieved_at_utc": "2026-10-20T09:25:00Z",
                "archived_at_utc": "2026-10-20T09:30:00Z",
                "fixture_id_pointer": "/fixture_id",
                "json_pointer": "/" + field,
                "expected_value": row[field],
            })
            bodies[capture_id] = raw
        archives[match_id] = {"captures": captures, "raw_bodies": bodies}
    data["historical_xg_archives"] = archives
    data["require_historical_xg_archives"] = True
    return data


class HistoricalXgArchiveTests(unittest.TestCase):
    def test_archive_bytes_bind_into_m100_analysis(self):
        data = with_archives()
        original = copy.deepcopy(data)
        result = analyze(data)
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertEqual(result["historical_xg_evidence_audit"]["audited_match_count"], 4)
        self.assertEqual(result["historical_xg_evidence_audit"]["status"],
                         "HISTORICAL_XG_BYTES_BOUND_UNAUTHENTICATED")
        self.assertFalse(result["historical_xg_evidence_audit"]["source_authenticated"])
        self.assertFalse(result["production_ready"])
        self.assertEqual(result["direction"], "NO_CALL")
        self.assertEqual(original, data)
        self.assertEqual(set(result["research_forecast"]["eligible_history_ids"]), set(data["historical_xg_archives"]))

    def test_existing_research_without_archives_is_still_not_production_ready(self):
        result = analyze(envelope())
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertEqual(result["historical_xg_evidence_audit"]["status"], "NOT_PROVIDED")
        self.assertFalse(result["production_ready"])

    def test_requiring_missing_archives_blocks(self):
        data = envelope()
        data["require_historical_xg_archives"] = True
        result = analyze(data)
        self.assertEqual(result["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertIsNone(result["research_forecast"]["probabilities"])
        self.assertIsNone(result["market_comparison"]["1x2"])

    def test_missing_one_archive_blocks_entire_forecast(self):
        data = with_archives()
        del data["historical_xg_archives"]["m0"]
        result = analyze(data)
        self.assertEqual(result["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertIsNone(result["research_forecast"]["probabilities"])
        self.assertEqual(result["market_comparison"]["totals"], [])

    def test_source_bytes_tampered_block_all(self):
        data = with_archives()
        data["historical_xg_archives"]["m1"]["raw_bodies"]["m1-home_xg"] = b'{"fixture_id":"m1","home_xg":8}'
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_xg_rewritten_but_archive_unchanged_block(self):
        data = with_archives()
        data["history"][1]["home_xg"] = 5.0
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_capture_identity_conflict_blocks(self):
        data = with_archives()
        data["historical_xg_archives"]["m2"]["captures"][0]["match_id"] = "wrong"
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_archive_claim_after_declared_data_availability_blocks(self):
        data = with_archives()
        data["historical_xg_archives"]["m0"]["captures"][0]["archived_at_utc"] = "2026-10-20T10:30:00Z"
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_pre_match_date_fake_capture_blocks(self):
        data = with_archives()
        data["historical_xg_archives"]["m0"]["captures"][0]["observed_at_utc"] = "2026-10-01T10:00:00Z"
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_wrong_source_url_blocks(self):
        data = with_archives()
        data["historical_xg_archives"]["m3"]["captures"][0]["source_url"] = "https://elsewhere.example/xg"
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_duplicate_xg_side_blocks(self):
        data = with_archives()
        data["historical_xg_archives"]["m2"]["captures"][1]["measurement_field"] = "home_xg"
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_extra_archive_cannot_enter_baseline(self):
        data = with_archives()
        data["historical_xg_archives"]["extra"] = data["historical_xg_archives"]["m0"]
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_optional_but_supplied_invalid_archive_also_blocks(self):
        data = with_archives()
        data["require_historical_xg_archives"] = False
        data["historical_xg_archives"]["m3"]["raw_bodies"] = {}
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_non_boolean_required_flag_cannot_bypass(self):
        data = with_archives()
        data["require_historical_xg_archives"] = "false"
        self.assertEqual(analyze(data)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_market_prices_do_not_change_archive_bound_forecast(self):
        data = with_archives()
        first = analyze(data)
        for quote in data["market_quotes"]["1x2"]:
            quote.update(home=20.0, draw=10.0, away=1.1)
        second = analyze(data)
        self.assertEqual(first["research_forecast"], second["research_forecast"])
        self.assertNotEqual(first["market_comparison"]["1x2"], second["market_comparison"]["1x2"])

    def test_unavailable_history_is_not_required_in_archive(self):
        data = with_archives()
        data["history"].append({
            **data["history"][0], "match_id": "late", "date": "2026-10-16",
            "available_at_utc": "2026-10-22T10:00:00Z",
            "home_xg": 8.0,
        })
        result = analyze(data)
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertEqual(result["historical_xg_evidence_audit"]["audited_match_count"], 4)
        self.assertEqual(result["research_forecast"]["excluded"]["not_available_at_cutoff"], 1)


if __name__ == "__main__":
    unittest.main()
