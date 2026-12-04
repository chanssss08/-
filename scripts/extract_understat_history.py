"""Extract measured historical xG with current receipt availability, never backdate."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import io
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from market_validation.common import _instant


def extract_capture(directory, *, league_code, season, competition):
    root = Path(directory)
    receipt = json.loads((root / "receipt.json").read_bytes())
    if (not isinstance(receipt, dict) or receipt.get("schema_version") != 1
            or receipt.get("status") != "RAW_CAPTURE_ONLY" or receipt.get("http_status") != 200
            or receipt.get("body_file") != "response.bin" or _instant(receipt.get("retrieved_at_utc")) is None):
        raise ValueError("invalid capture receipt")
    if (not isinstance(league_code, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", league_code)
            or type(season) is not int or not 2014 <= season <= 2100
            or not isinstance(competition, str) or not competition.strip()):
        raise ValueError("explicit league, season and competition mapping required")
    for key in ("request_url", "response_url"):
        url = urlsplit(receipt.get(key, ""))
        if (url.scheme != "https" or url.hostname != "understat.com" or url.username or url.password
                or url.path != f"/getLeagueData/{league_code}/{season}"):
            raise ValueError("capture does not match requested Understat league/season")
    raw = (root / "response.bin").read_bytes()
    if (hashlib.sha256(raw).hexdigest() != receipt.get("body_sha256")
            or type(receipt.get("body_bytes")) is not int or len(raw) != receipt["body_bytes"]):
        raise ValueError("raw source integrity mismatch")
    encoding = receipt.get("response_headers", {}).get("Content-Encoding", "identity").lower()
    if encoding == "gzip" or (encoding == "identity" and raw.startswith(bytes((0x1f, 0x8b)))):
        # Some Understat responses use gzip even when the encoding header is
        # missing; detect magic bytes without changing the SHA of original raw.
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            body = stream.read(16_000_001)
    elif encoding == "identity":
        body = raw
    else:
        raise ValueError("unsupported content encoding")
    if len(body) > 16_000_000:
        raise ValueError("decoded source exceeds size limit")
    data = json.loads(body)
    if not isinstance(data, dict) or not isinstance(data.get("dates"), list):
        raise ValueError("historical match array missing")
    rows, outcomes, skipped, seen = [], [], [], set()
    for i, item in enumerate(data["dates"]):
        if not isinstance(item, dict):
            raise ValueError(f"row {i}: invalid match object")
        if item.get("isResult") is not True:
            skipped.append({"index": i, "reason": "not_completed"})
            continue
        try:
            identifier = item["id"]
            if not isinstance(identifier, str) or not identifier.isdigit() or identifier in seen:
                raise ValueError("duplicate or invalid source match ID")
            stamp = datetime.strptime(item["datetime"], "%Y-%m-%d %H:%M:%S")
            if stamp.strftime("%Y-%m-%d %H:%M:%S") != item["datetime"] or stamp.year not in (season, season + 1):
                raise ValueError("invalid season/date")
            names = [item[s]["title"] for s in ("h", "a")]
            if any(not isinstance(v, str) or not v.strip() for v in names) or names[0].strip().casefold() == names[1].strip().casefold():
                raise ValueError("invalid team labels")
            values = [item["xG"][s] for s in ("h", "a")]
            if any(isinstance(v, bool) for v in values):
                raise ValueError("invalid measured xG")
            values = list(map(float, values))
            if any(not math.isfinite(v) or not 0 <= v <= 20 for v in values):
                raise ValueError("invalid measured xG")
            seen.add(identifier)
            rows.append({"match_id": "understat:" + identifier, "competition": competition,
                         "date": stamp.date().isoformat(), "home_team": names[0], "away_team": names[1],
                         "home_xg": values[0], "away_xg": values[1], "completed": True,
                         "available_at_utc": receipt["retrieved_at_utc"],
                         "source_url": f"https://understat.com/match/{identifier}",
                         "source_body_sha256": receipt["body_sha256"], "source_pointer": f"/dates/{i}",
                         "source_calendar_timestamp": item["datetime"], "source_calendar_timezone_verified": False})
            if "goals" in item:
                goals = item["goals"]
                values = [goals[s] for s in ("h", "a")]
                if any(isinstance(v, bool) or not isinstance(v, (str, int)) or not str(v).isdigit()
                       or not 0 <= int(v) <= 50 for v in values):
                    raise ValueError("invalid completed match goals")
                outcomes.append({"match_id": "understat:" + identifier, "competition": competition,
                                 "date": stamp.date().isoformat(), "home_team": names[0], "away_team": names[1],
                                 "home_goals": int(values[0]), "away_goals": int(values[1]),
                                 "source_body_sha256": receipt["body_sha256"], "source_pointer": f"/dates/{i}/goals"})
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"row {i}: {exc}") from exc
    return {"status": "CURRENT_CAPTURE_HISTORICAL_XG", "rows": rows, "outcomes": outcomes, "skipped": skipped,
            "source_body_sha256": receipt["body_sha256"], "available_at_utc": receipt["retrieved_at_utc"],
            "historical_availability_verified": False, "production_ready": False,
            "note": "Available now from this capture; not attested available before historical matches."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", type=Path, required=True)
    parser.add_argument("--league-code", required=True)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--competition", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = extract_capture(args.capture_dir, league_code=args.league_code, season=args.season, competition=args.competition)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError) as exc:
        print(f"EXTRACTION_BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"records": len(result["rows"]), "skipped": len(result["skipped"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
