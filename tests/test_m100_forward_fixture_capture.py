"""Prospective fixture collection must retain real bytes, fail closed, never invent xG."""
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.m100_forward_fixture_capture import (
    ALLOWED_LEAGUES, LOOKUP_OFFSETS, main, prospective_index
)

CURRENT = datetime(2026, 10, 23, 12, 0, tzinfo=timezone.utc)
OBSERVED = "2026-10-23T12:01:00Z"
KICKOFF = "2026-10-24T15:00:00Z"


def fixture(mid="espn:eng.1:222", kickoff=KICKOFF, home="Home FC",
            away="Away FC", home_id="h1", away_id="a1"):
    return {
        "match_id": mid,
        "competition": "Premier League",
        "kickoff_utc": kickoff,
        "teams": {"home": {"id": home_id, "name": home},
                  "away": {"id": away_id, "name": away}},
        "fixture_evidence": {"event_id": {"raw_value": mid.split(":")[-1],
                           "json_pointer": "/events/0/id",
                           "raw_value_sha256": "f" * 64}},
        "markets": [], "market_errors": [],
    }


def offline(*, records_by_day=None, failing_days=(), bad_receipts=(), rejected_by_day=None):
    found = records_by_day or {}
    failed = set(failing_days)
    bad = set(bad_receipts)
    rejected = rejected_by_day or {}
    def capture_fn(url, output_root, *, provider_id, upstream_group, timeout, max_bytes):
        league = provider_id.removeprefix("espn-")
        day = url.rsplit("=", 1)[-1]
        if day in failed:
            raise OSError("simulated provider unavailable")
        directory = Path(output_root, provider_id + "-" + day)
        directory.mkdir()
        body = json.dumps({"league": league, "day": day}).encode()
        receipt = {
            "body_sha256": hashlib.sha256(body).hexdigest(),
            "retrieved_at_utc": OBSERVED,
            "response_url": url,
        }
        (directory / "response.bin").write_bytes(body)
        (directory / "receipt.json").write_text(json.dumps(receipt))
        return directory, receipt
    def extract_fn(directory, league):
        day = Path(directory).name.rsplit("-", 1)[-1]
        receipt = json.loads((Path(directory) / "receipt.json").read_text())
        return {
            "status": "EXTRACTED_UNVERIFIED_SOURCE_FIELDS",
            "source_body_sha256": ("invalid" if day in bad
                                   else receipt["body_sha256"]),
            "source_url": receipt["response_url"],
            "retrieved_at_utc": receipt["retrieved_at_utc"],
            "records": found.get(day, []),
            "rejected_events": rejected.get(day, []),
            "production_ready": False,
        }
    return capture_fn, extract_fn


def run(root, *, records_by_day=None, failing_days=(), bad_receipts=(),
        rejected_by_day=None, leagues=("eng.1",), **kwargs):
    capture, extract = offline(records_by_day=records_by_day,
                               failing_days=failing_days,
                               bad_receipts=bad_receipts,
                               rejected_by_day=rejected_by_day)
    return prospective_index(root, now_utc=CURRENT, leagues=leagues,
                             capture_fn=capture, extract_fn=extract, **kwargs)


class ForwardFixtureAcquisitionTests(unittest.TestCase):
    def test_exact_provider_lookups_save_real_receipt_and_raw_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection",
                         records_by_day={"20261024": [fixture()]})
            self.assertEqual(result["raw_captures_saved"], len(LOOKUP_OFFSETS))
            self.assertEqual(result["scheduled_fixtures_observed"], 1)
            self.assertEqual(result["status"], "ALL_REQUESTED_SNAPSHOTS_CAPTURED_RESEARCH_ONLY")
            original = result["source_captures"][0]
            path = Path(d, "collection", original["raw_capture_dir"])
            raw = (path / "response.bin").read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), original["raw_body_sha256"])
            self.assertEqual(hashlib.sha256((path / "receipt.json").read_bytes()).hexdigest(),
                             original["receipt_sha256"])

    def test_forward_ledger_never_calls_matches_production_predictions(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", records_by_day={"20261024": [fixture()]})
        self.assertEqual(result["forecast_count"], 0)
        self.assertEqual(result["formally_scored_predictions"], 0)
        self.assertFalse(result["predeclared_frozen_prediction_cohort"])
        self.assertFalse(result["publisher_identity_independently_authenticated"])
        self.assertFalse(result["historical_xg_prematch_eligibility_verified"])
        self.assertFalse(result["production_ready"])
        self.assertEqual(result["fixtures"][0]["m100_direction"], "NO_CALL")
        self.assertFalse(result["fixtures"][0]["forecast_frozen"])
        self.assertFalse(result["fixtures"][0]["independently_corroborated"])

    def test_wrong_competition_identity_rejected_not_promoted(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection",
                         records_by_day={"20261024": [fixture(mid="espn:ger.1:222")]})
            self.assertEqual(result["scheduled_fixtures_observed"], 0)
            self.assertEqual(result["status"], "PARTIAL_CAPTURE_WITH_EXPLICIT_ERRORS")
            self.assertIn("fixture_identity", str(result["errors"]))

    def test_future_starts_outside_48h_cannot_enter_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", records_by_day={
                "20261024": [fixture(kickoff="2026-10-28T15:00:00Z")]})
            self.assertEqual(result["scheduled_fixtures_observed"], 0)
            self.assertEqual(result["forecast_count"], 0)

    def test_already_started_games_not_marked_prematch(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", records_by_day={
                "20261024": [fixture(kickoff="2026-10-23T11:00:00Z")]})
            self.assertEqual(result["scheduled_fixtures_observed"], 0)

    def test_duplicate_fixture_same_identity_merges_source_observations(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", records_by_day={
                "20261023": [fixture()], "20261024": [fixture()]})
            self.assertEqual(result["scheduled_fixtures_observed"], 1)
            self.assertEqual(len(result["fixtures"][0]["observations"]), 2)

    def test_conflicting_fixture_identity_suppresses_whole_match(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", records_by_day={
                "20261023": [fixture()],
                "20261024": [fixture(home="Different Home")]})
            self.assertEqual(result["scheduled_fixtures_observed"], 0)
            self.assertEqual(result["fixture_identity_conflicts_suppressed"],
                             ["espn:eng.1:222"])
            self.assertEqual(result["status"], "PARTIAL_CAPTURE_WITH_EXPLICIT_ERRORS")

    def test_network_errors_do_not_fabricate_or_promote_success(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", failing_days={"20261023"},
                         records_by_day={"20261024": [fixture()]})
            self.assertEqual(result["raw_captures_saved"], 3)
            self.assertEqual(result["missing_or_rejected_snapshots"], 1)
            self.assertEqual(result["scheduled_fixtures_observed"], 1)
            self.assertEqual(result["status"], "PARTIAL_CAPTURE_WITH_EXPLICIT_ERRORS")

    def test_all_network_failures_have_zero_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection",
                         failing_days={"20261022","20261023","20261024","20261025"})
            self.assertEqual(result["status"], "SOURCE_CAPTURE_UNAVAILABLE")
            self.assertEqual(result["raw_captures_saved"], 0)
            self.assertEqual(result["scheduled_fixtures_observed"], 0)

    def test_unbound_extracted_sha_rejects_capture_as_success(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", bad_receipts={"20261024"})
            self.assertEqual(result["raw_captures_saved"], 3)
            self.assertEqual(result["status"], "PARTIAL_CAPTURE_WITH_EXPLICIT_ERRORS")
            self.assertEqual(result["scheduled_fixtures_observed"], 0)

    def test_rejected_provider_event_count_is_not_a_valid_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", rejected_by_day={
                "20261024": [{"pointer": "/events/0", "reason": "unconfirmed kickoff"}]})
            self.assertEqual(result["scheduled_fixtures_observed"], 0)
            entry = next(r for r in result["source_captures"]
                         if r["requested_provider_date"] == "20261024")
            self.assertEqual(entry["rejected_event_count"], 1)

    def test_teams_with_duplicate_provider_ids_are_not_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", records_by_day={
                "20261024": [fixture(home_id="same", away_id="same")]})
            self.assertEqual(result["scheduled_fixtures_observed"], 0)
            self.assertEqual(result["status"], "PARTIAL_CAPTURE_WITH_EXPLICIT_ERRORS")

    def test_bad_horizon_duplicates_and_unknown_league_are_rejected(self):
        for kwargs in ({"horizon_hours": 0}, {"horizon_hours": True},
                       {"leagues": ["eng.1", "eng.1"]},
                       {"leagues": ["not-real"]}, {"leagues": []}):
            with self.subTest(kwargs=kwargs), tempfile.TemporaryDirectory() as d:
                capture, extract = offline()
                with self.assertRaises(ValueError):
                    prospective_index(Path(d) / "collection", now_utc=CURRENT,
                                      capture_fn=capture, extract_fn=extract, **kwargs)

    def test_cli_writes_index_not_prediction_index(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d, "forward-run")
            with patch("scripts.m100_forward_fixture_capture.prospective_index") as collect:
                collect.return_value = {
                    "status": "ALL_REQUESTED_SNAPSHOTS_CAPTURED_RESEARCH_ONLY",
                    "raw_captures_saved": 1,
                    "scheduled_fixtures_observed": 1,
                    "errors": [],
                    "forecast_count": 0, "production_ready": False,
                }
                # Simulate prospective_index creating its captures folder.
                def create_work(path, **kwargs):
                    (path/"captures").mkdir(parents=True)
                    return collect.return_value
                collect.side_effect = create_work
                self.assertEqual(main(["--output-dir", str(root), "--leagues", "eng.1"]), 0)
            self.assertTrue((root / "forward_index.json").is_file())
            self.assertFalse((root / "m100_evidence_index.json").exists())
            self.assertEqual(json.loads((root / "forward_index.json").read_text())["forecast_count"], 0)

    def test_default_leagues_include_relevant_european_competitions(self):
        self.assertTrue({"eng.1", "eng.2", "ger.1", "esp.1", "ita.1", "fra.1", "por.1", "ned.1"}.issubset(ALLOWED_LEAGUES))

    def test_australian_aleague_is_discoverable_without_fake_model_xg(self):
        self.assertIn("aus.1", ALLOWED_LEAGUES)
        with tempfile.TemporaryDirectory() as d:
            result = run(Path(d) / "collection", leagues=("aus.1",),
                         records_by_day={"20261024": [
                             fixture(mid="espn:aus.1:222",
                                     home="Melbourne Victory",
                                     away="Melbourne City")]})
        self.assertEqual(result["scheduled_fixtures_observed"], 1)
        self.assertEqual(result["fixtures"][0]["match_id"], "espn:aus.1:222")
        self.assertFalse(result["fixtures"][0]["historical_xg_validated_for_fixture"])
        self.assertEqual(result["fixtures"][0]["m100_direction"], "NO_CALL")
        self.assertEqual(result["forecast_count"], 0)



if __name__ == "__main__":
    unittest.main()
