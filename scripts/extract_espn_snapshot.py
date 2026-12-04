"""Extract scheduled fixtures and single-provider quotes from captured ESPN JSON.

Never emits an eligible engine envelope: market period and publisher quote time
are not established by this feed's `close` field name or local retrieval time.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


def instant(value):
    if not isinstance(value, str):
        raise ValueError("timezone-aware timestamp required")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("timezone-aware timestamp required")
    return result.astimezone(timezone.utc)


def american_decimal(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not re.fullmatch(r"[+-]?\d+", str(value)):
        raise ValueError("invalid American odds")
    value = int(value)
    if abs(value) < 100 or abs(value) > 1_000_000:
        raise ValueError("American odds outside supported range")
    return 1 + (value / 100 if value > 0 else 100 / abs(value))


def line(value, prefix=""):
    if not isinstance(value, str) or (prefix and not value.startswith(prefix)):
        raise ValueError("invalid line label")
    value = value[len(prefix):] if prefix else value
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value):
        raise ValueError("invalid line value")
    number = float(value)
    if not math.isfinite(number) or abs(number) > 20 or not (number * 4).is_integer():
        raise ValueError("unsupported line")
    return number


def bound(value, pointer):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {"raw_value": value, "json_pointer": pointer,
            "raw_value_sha256": hashlib.sha256(encoded.encode()).hexdigest()}


def extract(capture_dir, league):
    directory = Path(capture_dir)
    receipt_bytes = (directory / "receipt.json").read_bytes()
    receipt = json.loads(receipt_bytes)
    if (not isinstance(receipt, dict) or receipt.get("schema_version") != 1
            or receipt.get("status") != "RAW_CAPTURE_ONLY" or receipt.get("http_status") != 200
            or receipt.get("body_file") != "response.bin"):
        raise ValueError("invalid capture receipt")
    for key in ("request_url", "response_url"):
        url = urlsplit(receipt.get(key, ""))
        if (url.scheme != "https" or url.hostname != "site.api.espn.com" or url.username or url.password
                or url.path != f"/apis/site/v2/sports/soccer/{league}/scoreboard"):
            raise ValueError("capture URL does not match requested ESPN league")
    retrieved = instant(receipt.get("retrieved_at_utc"))
    started = instant(receipt.get("request_started_at_utc"))
    if started > retrieved:
        raise ValueError("capture times reversed")
    body = (directory / "response.bin").read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    if (digest != receipt.get("body_sha256") or type(receipt.get("body_bytes")) is not int
            or len(body) != receipt["body_bytes"]):
        raise ValueError("raw response does not match receipt")
    data = json.loads(body)
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise ValueError("scoreboard events array required")
    leagues = data.get("leagues")
    if (not isinstance(leagues, list) or len(leagues) != 1 or not isinstance(leagues[0], dict)
            or leagues[0].get("slug") != league or not isinstance(leagues[0].get("name"), str)):
        raise ValueError("league identity mismatch")
    records, rejected, seen = [], [], set()
    for i, event in enumerate(data["events"]):
        try:
            if not isinstance(event, dict) or not isinstance(event.get("id"), str) or not event["id"].isdigit():
                raise ValueError("invalid event identity")
            if event["id"] in seen:
                raise ValueError("duplicate event identity")
            seen.add(event["id"])
            comps = event.get("competitions")
            if not isinstance(comps, list) or len(comps) != 1 or not isinstance(comps[0], dict):
                raise ValueError("one competition required")
            comp = comps[0]
            kickoff = instant(event.get("date"))
            if comp.get("id") != event["id"] or instant(comp.get("date")) != kickoff or comp.get("timeValid") is not True:
                raise ValueError("conflicting or unconfirmed fixture time")
            for obj in (event, comp):
                status = obj.get("status", {}).get("type", {})
                if status.get("state") != "pre" or status.get("completed") is not False or status.get("name") != "STATUS_SCHEDULED":
                    raise ValueError("not explicitly scheduled")
            if retrieved >= kickoff:
                raise ValueError("captured at or after kickoff")
            competitors = comp.get("competitors")
            if not isinstance(competitors, list) or len(competitors) != 2:
                raise ValueError("two teams required")
            teams, pointers = {}, {}
            for j, competitor in enumerate(competitors):
                side = competitor["homeAway"]
                team = competitor["team"]
                if (side not in {"home", "away"} or side in teams or competitor.get("id") != team.get("id")
                        or not isinstance(team.get("id"), str) or not team["id"].isdigit()
                        or not isinstance(team.get("displayName"), str) or not team["displayName"].strip()):
                    raise ValueError("invalid team side or identity")
                teams[side] = {"id": team["id"], "name": team["displayName"]}
                base_team = f"/events/{i}/competitions/0/competitors/{j}/team"
                pointers[side] = {"id": bound(team["id"], base_team + "/id"),
                                  "name": bound(team["displayName"], base_team + "/displayName")}
            if teams["home"]["id"] == teams["away"]["id"] or teams["home"]["name"].casefold() == teams["away"]["name"].casefold():
                raise ValueError("teams must differ")
            record = {"match_id": f"espn:{league}:{event['id']}", "competition": leagues[0]["name"],
                      "kickoff_utc": kickoff.isoformat().replace("+00:00", "Z"), "teams": teams,
                      "fixture_evidence": {"event_id": bound(event["id"], f"/events/{i}/id"),
                                           "kickoff": bound(event["date"], f"/events/{i}/date"),
                                           "teams": pointers, "competition": bound(leagues[0]["name"], "/leagues/0/name")}, "markets": [], "market_errors": []}
            odds = comp.get("odds", [])
            if not isinstance(odds, list):
                raise ValueError("odds array required when supplied")
            for j, quote in enumerate(odds):
                base = f"/events/{i}/competitions/0/odds/{j}"
                for market in ("moneyline", "total", "pointSpread"):
                    if not isinstance(quote, dict) or market not in quote:
                        continue
                    try:
                        provider = quote["provider"]
                        if not isinstance(provider.get("id"), str) or not isinstance(provider.get("name"), str):
                            raise ValueError("provider identity required")
                        sides = {"moneyline": ("home", "draw", "away"), "total": ("over", "under"), "pointSpread": ("home", "away")}[market]
                        values = {s: quote[market][s]["close"] for s in sides}
                        prices = {s: american_decimal(v["odds"]) for s, v in values.items()}
                        lines = None
                        if market == "total":
                            lines = {s: line(values[s]["line"], "o" if s == "over" else "u") for s in sides}
                            if lines["over"] <= 0 or lines["over"] != lines["under"]:
                                raise ValueError("totals sides do not share one line")
                        elif market == "pointSpread":
                            lines = {s: line(values[s]["line"]) for s in sides}
                            if lines["home"] != -lines["away"]:
                                raise ValueError("spread sides are not opposite lines")
                        record["markets"].append({"market": market, "provider": {"id": provider["id"], "name": provider["name"]},
                            "source_snapshot_label": "close", "decimal_prices": prices, "side_lines": lines,
                            "raw_sides": {s: bound(v, base + f"/{market}/{s}/close") for s, v in values.items()},
                            "market_period": None, "publisher_observed_at_utc": None,
                            "production_eligible": False})
                    except (KeyError, TypeError, ValueError, AttributeError) as exc:
                        record["market_errors"].append({"pointer": base + "/" + market, "reason": str(exc)})
            records.append(record)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            rejected.append({"pointer": f"/events/{i}", "reason": str(exc)})
    return {"schema_version": 1, "extractor": "espn-scoreboard-v1", "status": "EXTRACTED_UNVERIFIED_SOURCE_FIELDS",
            "source_body_sha256": digest, "source_receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
            "source_url": receipt["response_url"], "retrieved_at_utc": receipt["retrieved_at_utc"],
            "records": records, "rejected_events": rejected, "source_event_count": len(data["events"]),
            "independent_cross_validation_passed": False, "production_ready": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", required=True, type=Path)
    parser.add_argument("--league", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = extract(args.capture_dir, args.league)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError) as exc:
        print(f"EXTRACTION_FAILED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"records": len(result["records"]), "rejected_events": len(result["rejected_events"]),
                      "production_ready": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
