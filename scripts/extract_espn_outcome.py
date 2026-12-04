"""Bind regulation-time results to a captured ESPN response and exact target."""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

LEAGUES = {"esp.1": "spain_la_liga", "eng.1": "england_premier_league",
           "ger.1": "germany_bundesliga", "ita.1": "italy_serie_a",
           "fra.1": "france_ligue_1"}


def instant(value):
    if not isinstance(value, str):
        raise ValueError("timestamp string required")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone required")
    return result


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key: " + key)
        result[key] = value
    return result


def extract(directory, target):
    """Malformed or conflicting source data cannot produce a scored outcome."""
    try:
        return _extract(directory, target)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("malformed outcome source or target") from exc


def _extract(directory, target):
    directory = Path(directory)
    receipt = json.loads((directory / "receipt.json").read_bytes(), object_pairs_hook=unique_object)
    namespace, league, event_id = target["match_id"].split(":")
    if namespace != "espn" or league not in LEAGUES or LEAGUES[league] != target["competition"] or not event_id.isdigit():
        raise ValueError("unsupported competition identity")
    if (receipt.get("schema_version") != 1 or receipt.get("status") != "RAW_CAPTURE_ONLY"
            or receipt.get("http_status") != 200 or receipt.get("body_file") != "response.bin"):
        raise ValueError("invalid receipt")
    for key in ("request_url", "response_url"):
        url = urlsplit(receipt[key])
        if (url.scheme != "https" or url.netloc != "site.api.espn.com"
                or url.path != f"/apis/site/v2/sports/soccer/{league}/scoreboard"):
            raise ValueError("source URL mismatch")
    observed = instant(receipt["retrieved_at_utc"])
    if not instant(receipt["request_started_at_utc"]) <= observed <= datetime.now(timezone.utc):
        raise ValueError("invalid capture time")
    body = (directory / "response.bin").read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    if (receipt.get("body_sha256") != digest or type(receipt.get("body_bytes")) is not int
            or receipt["body_bytes"] != len(body)):
        raise ValueError("raw body integrity failure")
    data = json.loads(body, object_pairs_hook=unique_object)
    if len(data["leagues"]) != 1 or data["leagues"][0]["slug"] != league:
        raise ValueError("league mismatch")
    matches = [(i, e) for i, e in enumerate(data["events"]) if e.get("id") == event_id]
    if len(matches) != 1:
        raise ValueError("unique event required")
    index, event = matches[0]
    if len(event["competitions"]) != 1:
        raise ValueError("unique competition required")
    comp = event["competitions"][0]
    kickoff = instant(target["kickoff_utc"])
    if (comp["id"] != event_id or comp.get("timeValid") is not True
            or instant(event["date"]) != kickoff or instant(comp["date"]) != kickoff):
        raise ValueError("fixture time identity mismatch")
    teams = comp["competitors"]
    if len(teams) != 2 or {t["homeAway"] for t in teams} != {"home", "away"}:
        raise ValueError("two distinct sides required")
    scores, pointers, ids = {}, {}, []
    for j, item in enumerate(teams):
        side, team = item["homeAway"], item["team"]
        if (team["displayName"] != target[side + "_team"]
                or not isinstance(team["id"], str) or not team["id"].isdigit()
                or item.get("id") != team["id"]
                or (target.get(side + "_id") is not None and target[side + "_id"] != team["id"])):
            raise ValueError("team identity mismatch")
        ids.append(team["id"])
        scores[side] = item.get("score")
        pointers[side] = f"/events/{index}/competitions/0/competitors/{j}"
    if ids[0] == ids[1]:
        raise ValueError("duplicate team")
    statuses = [obj["status"] for obj in (event, comp)]
    if statuses[0]["type"] != statuses[1]["type"]:
        raise ValueError("conflicting event and competition status")
    for obj in (event, comp, *teams):
        if obj.get("shootout") is True or obj.get("shootoutScore") is not None:
            raise ValueError("shootout result requires separate regulation evidence")
    if all(s["type"].get("completed") is False and
           (s["type"].get("state"), s["type"].get("name")) in
           {("pre", "STATUS_SCHEDULED"), ("in", "STATUS_IN_PROGRESS"),
            ("in", "STATUS_HALFTIME")} for s in statuses):
        return {"status": "WAITING_FOR_FULL_TIME", "match_id": target["match_id"],
                "production_ready": False}
    if not all(s["type"].get("completed") is True and s["type"].get("state") == "post"
               and s["type"].get("name") == "STATUS_FULL_TIME"
               and type(s.get("period")) is int and s["period"] == 2
               for s in statuses):
        raise ValueError("explicit regulation full time required")
    if observed <= kickoff:
        raise ValueError("result observed before kickoff")
    for side, value in scores.items():
        if not isinstance(value, str) or not re.fullmatch(r"0|[1-9][0-9]?", value) or int(value) > 50:
            raise ValueError("invalid final score")
    return {**{k: target[k] for k in ("match_id", "competition", "home_team", "away_team", "kickoff_utc")},
            "completed": True, "home_goals": int(scores["home"]), "away_goals": int(scores["away"]),
            "retrieved_at_utc": receipt["retrieved_at_utc"], "source_url": receipt["response_url"],
            "source_body_sha256": digest, "raw_competitor_pointers": pointers,
            "source_authenticated": False, "production_ready": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = extract(args.capture, json.loads(Path(args.input).read_bytes())["target"])
    with Path(args.output).open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
