import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.extract_espn_snapshot import american_decimal, extract


def fixture():
    status = {"type": {"name": "STATUS_SCHEDULED", "state": "pre", "completed": False}}
    teams = [{"id": "1", "homeAway": "home", "team": {"id": "1", "displayName": "Home"}, "score": "0"},
             {"id": "2", "homeAway": "away", "team": {"id": "2", "displayName": "Away"}, "score": "0"}]
    odds = {"provider": {"id": "100", "name": "Synthetic book"},
            "moneyline": {s: {"close": {"odds": p}} for s, p in [("home", "+120"), ("draw", "+300"), ("away", "-125")]},
            "total": {"over": {"close": {"odds": "+110", "line": "o2.5"}}, "under": {"close": {"odds": "-130", "line": "u2.5"}}},
            "pointSpread": {"home": {"close": {"odds": "-110", "line": "+0.25"}}, "away": {"close": {"odds": "-110", "line": "-0.25"}}}}
    comp = {"id": "10", "date": "2026-10-24T14:00Z", "timeValid": True,
            "status": copy.deepcopy(status), "competitors": teams, "odds": [odds]}
    return {"leagues": [{"slug": "eng.1", "name": "English Premier League"}],
            "events": [{"id": "10", "date": comp["date"], "status": status, "competitions": [comp]}]}


class ExtractionTests(unittest.TestCase):
    def save(self, root, data=None):
        root = Path(root)
        body = json.dumps(data if data is not None else fixture()).encode()
        receipt = {"schema_version": 1, "status": "RAW_CAPTURE_ONLY", "http_status": 200,
                   "request_url": "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard?dates=20261024",
                   "response_url": "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard?dates=20261024",
                   "retrieved_at_utc": "2026-10-20T11:00:01Z", "request_started_at_utc": "2026-10-20T11:00:00Z",
                   "body_file": "response.bin", "body_bytes": len(body), "body_sha256": hashlib.sha256(body).hexdigest()}
        (root / "response.bin").write_bytes(body)
        (root / "receipt.json").write_text(json.dumps(receipt))

    def test_actual_side_order_conversion_and_evidence_pointer(self):
        data = fixture()
        data["events"][0]["competitions"][0]["competitors"].reverse()
        with tempfile.TemporaryDirectory() as root:
            self.save(root, data)
            report = extract(root, "eng.1")
            row = report["records"][0]
            self.assertEqual(row["teams"]["home"]["name"], "Home")
            ml = row["markets"][0]
            self.assertEqual(ml["decimal_prices"], {"home": 2.2, "draw": 4.0, "away": 1.8})
            self.assertIsNone(ml["publisher_observed_at_utc"])
            self.assertIsNone(ml["market_period"])
            self.assertFalse(ml["production_eligible"])
            self.assertEqual(ml["raw_sides"]["home"]["json_pointer"], "/events/0/competitions/0/odds/0/moneyline/home/close")
            self.assertNotIn("score", json.dumps(row))

    def test_body_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            self.save(root)
            with (Path(root) / "response.bin").open("ab") as stream:
                stream.write(b" ")
            with self.assertRaisesRegex(ValueError, "does not match"):
                extract(root, "eng.1")

    def test_source_url_and_league_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            self.save(root)
            with self.assertRaises(ValueError):
                extract(root, "esp.1")

    def test_live_postmatch_and_at_kickoff_are_excluded(self):
        for state in ("in", "post", "pre"):
            data = fixture()
            event = data["events"][0]
            if state == "pre":
                event["date"] = event["competitions"][0]["date"] = "2026-10-20T11:00:01Z"
            else:
                event["status"]["type"]["state"] = state
            with self.subTest(state=state), tempfile.TemporaryDirectory() as root:
                self.save(root, data)
                report = extract(root, "eng.1")
                self.assertEqual(report["records"], [])
                self.assertEqual(len(report["rejected_events"]), 1)

    def test_no_cross_line_or_cross_side_quote_assembly(self):
        data = fixture()
        quote = data["events"][0]["competitions"][0]["odds"][0]
        quote["total"]["under"]["close"]["line"] = "u3.5"
        quote["pointSpread"]["away"]["close"]["line"] = "+0.25"
        with tempfile.TemporaryDirectory() as root:
            self.save(root, data)
            row = extract(root, "eng.1")["records"][0]
            self.assertEqual([m["market"] for m in row["markets"]], ["moneyline"])
            self.assertEqual(len(row["market_errors"]), 2)

    def test_same_side_teams_and_conflicting_kickoff_rejected(self):
        for field in ("team", "date"):
            data = fixture()
            comp = data["events"][0]["competitions"][0]
            if field == "team":
                comp["competitors"][1]["homeAway"] = "home"
            else:
                comp["date"] = "2026-10-25T14:00Z"
            with tempfile.TemporaryDirectory() as root:
                self.save(root, data)
                self.assertEqual(extract(root, "eng.1")["records"], [])

    def test_malformed_american_odds_never_become_prices(self):
        for value in (True, 0, 99, "EVEN", "1.5", float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                american_decimal(value)


if __name__ == "__main__":
    unittest.main()
