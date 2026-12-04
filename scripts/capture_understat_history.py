"""Acquire Understat's public league AJAX response using its documented page flow."""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.request import Request, build_opener, HTTPCookieProcessor

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.capture_source_snapshot import capture
from scripts.extract_understat_history import extract_capture


def acquire(league_code, season, output_dir):
    if (not isinstance(league_code, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", league_code)
            or type(season) is not int or not 2014 <= season <= 2100):
        raise ValueError("invalid league or season")
    page = f"https://understat.com/league/{league_code}/{season}"
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    session_initialized = False
    def public_ajax(request, timeout):
        nonlocal session_initialized
        if not session_initialized:
            # The site's public AJAX feed may require a first-party cookie.
            # Establish it lazily: mocked acquisition tests never call the network.
            landing = Request("https://understat.com/", headers={
                "User-Agent": "Mozilla/5.0 (compatible; M99FootballData/1.0)",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
            with opener.open(landing, timeout=timeout) as response:
                response.read(1024)
            session_initialized = True
        request.add_header("User-Agent", "Mozilla/5.0 (compatible; M99FootballData/1.0)")
        request.add_header("X-Requested-With", "XMLHttpRequest")
        request.add_header("Referer", page)
        request.add_header("Accept", "application/json, text/javascript, */*; q=0.01")
        return opener.open(request, timeout=timeout)
    return capture(f"https://understat.com/getLeagueData/{league_code}/{season}", output_dir,
                   provider_id=f"understat-{league_code.lower()}-{season}",
                   upstream_group="understat", opener=public_ajax)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league-code", required=True)
    parser.add_argument("--season", required=True, type=int)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--competition", required=True)
    parser.add_argument("--history-output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.history_output.exists():
            raise ValueError("history output already exists; choose a new snapshot filename")
        path, receipt = acquire(args.league_code, args.season, args.output_dir)
        result = extract_capture(path, league_code=args.league_code, season=args.season, competition=args.competition)
        with args.history_output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError, EOFError) as exc:
        print(f"HISTORY_ACQUISITION_FAILED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"capture_directory": str(path), "body_sha256": receipt["body_sha256"],
                      "history_rows": len(result["rows"]), "unfinished_rows_skipped": len(result["skipped"]),
                      "available_at_utc": receipt["retrieved_at_utc"], "production_ready": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
