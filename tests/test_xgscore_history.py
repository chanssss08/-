import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.extract_xgscore_history import extract, extract_metadata


class XgscoreHistoryTests(unittest.TestCase):
    def fixture(self):
        uid = lambda n: f"00000000-0000-0000-0000-{n:012d}"
        game = dict(gameId=uid(3), side="a", datetime="2025-10-01T19:00:00Z",
                    opponent=dict(id=uid(2), name="B"), goals=dict(s=2, c=1), xG=dict(s=1.7, c=0.4))
        table = dict(type="tournament", name="european-cup", rows=[dict(game=game)],
                     goals=dict(s=99, c=99))
        data = dict(gameId=uid(9), standings=[dict(team=dict(id=uid(1), name="A")),
                                             dict(team=dict(id=uid(2), name="B"))],
                    homeTeamMetadata=dict(gameTables=[table]),
                    awayTeamMetadata=dict(gameTables=[dict(type="tournament", name="european-cup", rows=[])]),
                    forecastScore=dict(h=99, a=99))
        event = {"@type": "SportsEvent", "startDate": "2026-05-20T19:00:00Z",
                 "endDate": "2026-05-20T21:00:00Z", "homeTeam": {"name": "A"}, "awayTeam": {"name": "B"}}
        state = {"key": {"u": "https://api.xgscore.io/metadata/game/" + uid(9), "s": 200, "b": data}}
        return state, event

    def capture(self, root, state, event):
        raw = ('<script type="application/ld+json">' + json.dumps(event) + '</script>'
               '<script type="application/json" id="serverApp-state">' + json.dumps(state) + '</script>').encode()
        receipt = dict(schema_version=1, status="RAW_CAPTURE_ONLY", http_status=200,
                       body_file="response.bin", body_bytes=len(raw), body_sha256=hashlib.sha256(raw).hexdigest(),
                       request_started_at_utc="2026-06-01T00:00:00Z", retrieved_at_utc="2026-06-01T00:01:00Z",
                       request_url="https://xgscore.io/europa-league/a-b/xg-statistics",
                       response_url="https://xgscore.io/europa-league/a-b/xg-statistics")
        (root / "response.bin").write_bytes(raw)
        (root / "receipt.json").write_text(json.dumps(receipt), encoding="utf8")

    def test_observed_values_and_away_orientation_exclude_forecasts(self):
        state, event = self.fixture()
        state["key"]["b"]["homeTeamMetadata"]["gameTables"].append(
            dict(type="recent", rows=[dict(game={"xG": {"s": 99, "c": 99}})]))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); self.capture(root, state, event)
            out = extract(root); row = out["rows"][0]
            self.assertEqual((row["home_team"], row["away_team"], row["home_xg"], row["away_xg"]), ("B", "A", .4, 1.7))
            self.assertEqual((row["home_goals"], row["away_goals"]), (1, 2))
            self.assertEqual(row["available_at_utc"], "2026-06-01T00:01:00Z")
            self.assertFalse(row["regulation_period_verified"])
            self.assertFalse(out["production_ready"])

    def test_raw_tamper_and_redirect_rejected(self):
        state, event = self.fixture()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); self.capture(root, state, event)
            with (root / "response.bin").open("ab") as f: f.write(b" ")
            with self.assertRaises(ValueError): extract(root)
            self.capture(root, state, event)
            r = json.loads((root / "receipt.json").read_bytes()); r["response_url"] += "?different-game=1"
            (root / "receipt.json").write_text(json.dumps(r))
            with self.assertRaises(ValueError): extract(root)

    def test_missing_invalid_xg_has_no_goals_fallback(self):
        for bad in (None, {"s": True, "c": .2}, {"s": float("nan"), "c": .2}, {"s": 21, "c": .2}):
            state, event = self.fixture()
            state["key"]["b"]["homeTeamMetadata"]["gameTables"][0]["rows"][0]["game"]["xG"] = bad
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as d:
                root = Path(d); self.capture(root, state, event)
                with self.assertRaises(ValueError): extract(root)

    def test_duplicate_identity_conflict_and_consistent_deduplication(self):
        state, event = self.fixture()
        table = state["key"]["b"]["homeTeamMetadata"]["gameTables"][0]
        table["rows"].append(copy.deepcopy(table["rows"][0]))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); self.capture(root, state, event)
            rows = extract(root)["rows"]
            self.assertEqual(len(rows), 1); self.assertEqual(len(rows[0]["source_pointers"]), 2)
            table["rows"][1]["game"]["xG"]["s"] = 2.0
            self.capture(root, state, event)
            with self.assertRaises(ValueError): extract(root)

    def test_missing_observation_is_audited_without_discarding_other_games(self):
        state, event = self.fixture()
        rows = state["key"]["b"]["homeTeamMetadata"]["gameTables"][0]["rows"]
        missing = copy.deepcopy(rows[0])
        missing["game"].update(gameId="00000000-0000-0000-0000-000000000007", xG={})
        rows.append(missing)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); self.capture(root, state, event)
            out = extract(root)
            self.assertEqual(len(out["rows"]), 1)
            self.assertEqual(out["rejected"][0]["reason"], "missing_observed_xg")
            self.assertEqual(out["rejected"][0]["match_id"], "xgscore:00000000-0000-0000-0000-000000000007")

    def test_future_or_wrong_identity_rejected(self):
        for mutation in ("date", "uuid", "side", "team", "event", "same_targets"):
            state, event = self.fixture(); data = state["key"]["b"]
            game = data["homeTeamMetadata"]["gameTables"][0]["rows"][0]["game"]
            if mutation == "date": game["datetime"] = event["startDate"]
            if mutation == "uuid": game["gameId"] = "invalid"
            if mutation == "side": game["side"] = "unknown"
            if mutation == "team": event["homeTeam"]["name"] = "Unmapped"
            if mutation == "event": data["gameId"] = game["gameId"]
            if mutation == "same_targets": event["awayTeam"]["name"] = event["homeTeam"]["name"]
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as d:
                root = Path(d); self.capture(root, state, event)
                with self.assertRaises(ValueError): extract(root)

    def api_capture(self, root, state):
        data = copy.deepcopy(state["key"]["b"])
        old_game = data["homeTeamMetadata"]["gameTables"][0]["rows"][0]["game"]
        data["gameId"] = old_game["gameId"]
        old_game.update(gameId="00000000-0000-0000-0000-000000000008", side="h",
                        datetime="2025-09-01T19:00:00Z",
                        opponent=dict(id="00000000-0000-0000-0000-000000000004", name="C"))
        raw = json.dumps(data).encode()
        receipt = dict(schema_version=1, status="RAW_CAPTURE_ONLY", http_status=200,
                       body_file="response.bin", body_bytes=len(raw), body_sha256=hashlib.sha256(raw).hexdigest(),
                       request_started_at_utc="2026-06-02T00:00:00Z", retrieved_at_utc="2026-06-02T00:01:00Z",
                       request_url="https://api.xgscore.io/metadata/game/" + data["gameId"],
                       response_url="https://api.xgscore.io/metadata/game/" + data["gameId"])
        (root / "response.bin").write_bytes(raw)
        (root / "receipt.json").write_text(json.dumps(receipt))
        return data, receipt

    def test_metadata_uses_hash_checked_parent_for_target_sides_and_time(self):
        state, event = self.fixture()
        with tempfile.TemporaryDirectory() as d:
            parent, api = Path(d) / "parent", Path(d) / "api"
            parent.mkdir(); api.mkdir(); self.capture(parent, state, event)
            self.api_capture(api, state)
            out = extract_metadata(api, parent, "xgscore:00000000-0000-0000-0000-000000000003")
            row = out["rows"][0]
            self.assertEqual((row["home_team"], row["away_team"]), ("B", "C"))
            self.assertEqual((row["home_xg"], row["away_xg"]), (1.7, .4))
            self.assertEqual(row["available_at_utc"], "2026-06-02T00:01:00Z")
            self.assertTrue(row["source_pointers"][0].startswith("/homeTeamMetadata/"))
            self.assertEqual(out["parent_binding"]["home_team_id"], "00000000-0000-0000-0000-000000000002")
            self.assertFalse(out["production_ready"])

    def test_metadata_rejects_response_url_team_and_parent_conflicts(self):
        state, event = self.fixture()
        for mutation in ("url", "game_id", "team_id", "parent_hash", "receipt_time", "unknown_target"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as d:
                parent, api = Path(d) / "parent", Path(d) / "api"
                parent.mkdir(); api.mkdir(); self.capture(parent, state, event)
                data, receipt = self.api_capture(api, state)
                target = "xgscore:00000000-0000-0000-0000-000000000003"
                if mutation == "url": receipt["response_url"] += "?other=1"
                if mutation == "game_id": data["gameId"] = "00000000-0000-0000-0000-000000000006"
                if mutation == "team_id": data["standings"][1]["team"]["id"] = "00000000-0000-0000-0000-000000000006"
                if mutation == "parent_hash":
                    with (parent / "response.bin").open("ab") as f: f.write(b" ")
                if mutation == "receipt_time":
                    receipt.update(request_started_at_utc="2026-05-31T00:00:00Z", retrieved_at_utc="2026-05-31T00:01:00Z")
                if mutation == "unknown_target": target = "xgscore:00000000-0000-0000-0000-000000000006"
                raw = json.dumps(data).encode()
                receipt.update(body_bytes=len(raw), body_sha256=hashlib.sha256(raw).hexdigest())
                (api / "response.bin").write_bytes(raw)
                (api / "receipt.json").write_text(json.dumps(receipt))
                with self.assertRaises(ValueError): extract_metadata(api, parent, target)


if __name__ == "__main__":
    unittest.main()
