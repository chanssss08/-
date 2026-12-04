"""Shared calendar and numeric contract for rolling xG diagnostics."""
from datetime import date
import math
from urllib.parse import urlsplit


def calendar_date(value):
    if not isinstance(value, str):
        raise ValueError("date must be an ISO calendar-date string")
    canonical = value.strip()
    try:
        parsed = date.fromisoformat(canonical)
    except ValueError as exc:
        raise ValueError("date must be a real YYYY-MM-DD calendar date") from exc
    if parsed.isoformat() != canonical:
        raise ValueError("date must use YYYY-MM-DD; timestamps require explicit upstream mapping")
    return canonical


def identifier(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("identifiers must be nonempty strings")
    return value.strip()


def finite_nonnegative(value):
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def history_parameters(window, minimum):
    if type(window) is not int or type(minimum) is not int or not 1 <= minimum <= window:
        raise ValueError("Require integer window >= minimum_history >= 1")


def fixture_identity(row):
    day = calendar_date(row.get("date"))
    league = identifier(row.get("league"))
    home = identifier(row.get("home_team"))
    away = identifier(row.get("away_team"))
    if home.casefold() == away.casefold():
        raise ValueError("home and away teams must differ")
    return day, league, home, away


def provenance(row):
    if row.get("source") != "Understat":
        raise ValueError("rolling xG requires declared Understat provenance")
    source_id = identifier(row.get("source_match_id"))
    url = identifier(row.get("source_url"))
    try:
        parsed = urlsplit(url)
        valid = (parsed.scheme in {"http", "https"} and bool(parsed.hostname)
                 and parsed.username is None and parsed.password is None
                 and not any(char.isspace() for char in url))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("source_url must be an HTTP(S) link with a host")
    return source_id, url
