"""Extract observed per-game xG from captured public historical game tables.

Forecast scores, aggregate table goals and current team stats are never inputs.
Competition and regulation-period identity still need external reconciliation.
"""
import hashlib
import json
import math
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from scripts.extract_espn_outcome import instant, unique_object


class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.active = None
        self.parts = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.active = dict(attrs)
            self.parts = []

    def handle_data(self, data):
        if self.active is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.active is not None:
            self.scripts.append((self.active, "".join(self.parts)))
            self.active = None


def _uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("canonical provider UUID required")
    return value


def _name(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("team name required")
    return value.strip()


def _pair(value, *, integer=False):
    values = [value[k] for k in ("s", "c")]
    if any(type(v) not in ((int,) if integer else (int, float))
           or not math.isfinite(v) or not 0 <= v <= (50 if integer else 20)
           for v in values):
        raise ValueError("invalid observed goals/xG")
    return values


def extract(directory):
    try:
        return _extract(Path(directory))
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("malformed historical xG source") from exc


def _capture(root):
    receipt = json.loads((root / "receipt.json").read_bytes(), object_pairs_hook=unique_object)
    raw = (root / "response.bin").read_bytes()
    if (receipt.get("schema_version") != 1 or receipt.get("status") != "RAW_CAPTURE_ONLY"
            or receipt.get("http_status") != 200 or receipt.get("body_file") != "response.bin"
            or type(receipt.get("body_bytes")) is not int or receipt["body_bytes"] != len(raw)
            or hashlib.sha256(raw).hexdigest() != receipt.get("body_sha256")):
        raise ValueError("invalid capture integrity")
    observed = instant(receipt["retrieved_at_utc"])
    if not instant(receipt["request_started_at_utc"]) <= observed <= datetime.now(timezone.utc):
        raise ValueError("invalid receipt time")
    if len(raw) > 8_000_000 or receipt.get("response_headers", {}).get("Content-Encoding", "identity") != "identity":
        raise ValueError("unsupported source encoding or size")
    return receipt, raw, observed


def _extract(root):
    receipt, raw, observed = _capture(root)
    urls = [urlsplit(receipt[k]) for k in ("request_url", "response_url")]
    if any(u.scheme != "https" or u.netloc != "xgscore.io" or u.query or u.fragment
           or not u.path.endswith("/xg-statistics") for u in urls) or urls[0] != urls[1]:
        raise ValueError("matching public xGscore match page required")
    parser = _Scripts()
    parser.feed(raw.decode("utf-8"))
    states = [json.loads(body, object_pairs_hook=unique_object) for attrs, body in parser.scripts
              if attrs.get("id") == "serverApp-state" and attrs.get("type") == "application/json"]
    events = [json.loads(body, object_pairs_hook=unique_object) for attrs, body in parser.scripts
              if attrs.get("type") == "application/ld+json"]
    events = [e for e in events if isinstance(e, dict) and e.get("@type") == "SportsEvent"]
    if len(states) != 1 or len(events) != 1 or not isinstance(states[0], dict):
        raise ValueError("one page event and hydration state required")
    event = events[0]
    target_start = instant(event["startDate"])
    if not target_start < instant(event["endDate"]) <= observed:
        raise ValueError("historical page event required")
    entries = [(key, value) for key, value in states[0].items()
               if isinstance(value, dict) and isinstance(value.get("u"), str)
               and value["u"].startswith("https://api.xgscore.io/metadata/game/")]
    if len(entries) != 1:
        raise ValueError("one match metadata response required")
    state_key, entry = entries[0]
    data = entry["b"]
    target_id = _uuid(data["gameId"])
    if entry.get("s") != 200 or entry["u"] != "https://api.xgscore.io/metadata/game/" + target_id:
        raise ValueError("metadata identity conflict")
    return _extract_tables(data, event, receipt, target_id, f"/{state_key}/b")


def extract_metadata(directory, parent_directory, match_id):
    """Bind a public API response to one game in a hash-checked parent page.

    Caller-supplied team names, side labels and kickoff times are not accepted.
    The parent page is re-extracted from raw bytes on every call.
    """
    try:
        parent = extract(parent_directory)
        matches = [r for r in parent["rows"] if r["match_id"] == match_id]
        if len(matches) != 1:
            raise ValueError("one historical parent observation required")
        target = matches[0]
        target_id = _uuid(match_id.removeprefix("xgscore:"))
        receipt, raw, observed = _capture(Path(directory))
        url = "https://api.xgscore.io/metadata/game/" + target_id
        if any(receipt.get(k) != url for k in ("request_url", "response_url")):
            raise ValueError("metadata URL does not match parent game")
        if not instant(target["kickoff_utc"]) < instant(target["available_at_utc"]) <= observed:
            raise ValueError("invalid parent acquisition or kickoff time")
        data = json.loads(raw, object_pairs_hook=unique_object)
        if data["gameId"] != target_id:
            raise ValueError("metadata response game identity mismatch")
        event = dict(startDate=target["kickoff_utc"],
                     homeTeam=dict(name=target["home_team"]), awayTeam=dict(name=target["away_team"]))
        expected = {s: target[s + "_team_id"] for s in ("home", "away")}
        result = _extract_tables(data, event, receipt, target_id, "", expected)
        result["parent_binding"] = {k: target[k] for k in (
            "match_id", "home_team_id", "away_team_id", "kickoff_utc", "source_url",
            "source_body_sha256", "source_pointers", "available_at_utc")}
        return result
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("malformed historical metadata or parent") from exc


def _extract_tables(data, event, receipt, target_id, prefix, expected_ids=None):
    target_start = instant(event["startDate"])
    rows, rejected, seen, target_teams = [], [], {}, set()
    for side in ("home", "away"):
        name = _name(event[side + "Team"]["name"])
        teams = [s["team"] for s in data["standings"] if s["team"]["name"] == name]
        if len(teams) != 1:
            raise ValueError("page team identity ambiguous")
        team_id = _uuid(teams[0]["id"])
        if team_id in target_teams:
            raise ValueError("page target teams must be distinct")
        target_teams.add(team_id)
        if expected_ids is not None and team_id != expected_ids[side]:
            raise ValueError("metadata team ID differs from parent")
        tables = data[side + "TeamMetadata"]["gameTables"]
        selected = [(i, t) for i, t in enumerate(tables)
                    if t.get("type") == "tournament" and t.get("name") == "european-cup"]
        if len(selected) != 1 or not isinstance(selected[0][1].get("rows"), list):
            raise ValueError("one European historical game table required")
        table_index, table = selected[0]
        for i, item in enumerate(table["rows"]):
            game = item["game"]
            match_id = _uuid(game["gameId"])
            played = instant(game["datetime"]).astimezone(timezone.utc)
            if match_id == target_id or not played < target_start:
                raise ValueError("target/future game in history")
            opponent = game["opponent"]
            opponent_id, opponent_name = _uuid(opponent["id"]), _name(opponent["name"])
            if opponent_id == team_id or name.casefold() == opponent_name.casefold():
                raise ValueError("distinct teams required")
            if game["side"] not in ("h", "a"):
                raise ValueError("explicit home/away orientation required")
            pointer = f"{prefix}/{side}TeamMetadata/gameTables/{table_index}/rows/{i}/game"
            values = game.get("xG")
            if values is None or isinstance(values, dict) and not {"s", "c"} <= values.keys():
                rejected.append(dict(match_id="xgscore:" + match_id, source_pointer=pointer,
                                     reason="missing_observed_xg"))
                continue
            xg, goals = _pair(game["xG"]), _pair(game["goals"], integer=True)
            ids, names = [team_id, opponent_id], [name, opponent_name]
            if game["side"] == "a":
                xg, goals, ids, names = xg[::-1], goals[::-1], ids[::-1], names[::-1]
            row = dict(match_id="xgscore:" + match_id, date=played.date().isoformat(),
                       kickoff_utc=played.isoformat().replace("+00:00", "Z"),
                       home_team_id=ids[0], away_team_id=ids[1], home_team=names[0], away_team=names[1],
                       home_xg=xg[0], away_xg=xg[1], home_goals=goals[0], away_goals=goals[1])
            if match_id in seen:
                if seen[match_id][0] != row:
                    raise ValueError("conflicting duplicate historical game")
                seen[match_id][1]["source_pointers"].append(pointer)
                continue
            enriched = dict(row, source_pointers=[pointer], available_at_utc=receipt["retrieved_at_utc"],
                            source_url=receipt["response_url"], source_body_sha256=receipt["body_sha256"],
                            competition_identity_verified=False, regulation_period_verified=False,
                            historical_prematch_availability_verified=False)
            seen[match_id] = (row, enriched)
            rows.append(enriched)
    if not rows:
        raise ValueError("no observed European historical games")
    return dict(rows=rows, rejected=rejected, page_event=event, metadata_game_id=target_id,
                source_independence_authenticated=False, production_ready=False,
                interpretation="Observed per-game xG only; reconcile competition and regulation period before fitting. Receipt time is current acquisition time.")
