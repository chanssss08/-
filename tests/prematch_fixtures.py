"""Synthetic data only. URLs and providers are test placeholders."""
from prematch_contract import evidence_sha256

AS_OF = "2026-10-19T11:00:00Z"
POLICY = {"allowed_bookmakers": ["synthetic-a", "synthetic-b"], "reference_bookmaker_id": "synthetic-a",
          "min_bookmakers": 2, "max_quote_age_seconds": 600, "max_feature_age_seconds": 3600}


def rehash(row):
    values = {"fixture": {key: row.get(key) for key in ("match_id", "competition", "home_team", "away_team", "kickoff_utc")},
              "xg": {"home": row.get("xg_home"), "away": row.get("xg_away")}}
    for name in ("odds_1x2", "asian_handicap", "totals", "lineups", "injuries", "historical_matches", "market_quotes"):
        values[name] = row.get(name)
    for name, value in values.items():
        if name in row["evidence"]:
            row["evidence"][name]["value_sha256"] = evidence_sha256(value)


def complete():
    row = {"match_id": "synthetic-001", "competition": "Test League", "home_team": "Home", "away_team": "Away",
           "kickoff_utc": "2026-10-19T12:00:00Z", "odds_format": "decimal", "market_period": "full_time",
           "odds_1x2": {"H": 2.1, "D": 3.2, "A": 3.6}, "xg_home": 1.3, "xg_away": .9,
           "asian_handicap": {"line": -.25, "home": 1.95, "away": 1.91, "line_basis": "home"},
           "totals": {"2.5": {"over": 1.9, "under": 1.95}},
           "lineups": {"status": "CONFIRMED", "home_xi": [f"H{i}" for i in range(11)], "away_xi": [f"A{i}" for i in range(11)]},
           "injuries": {"status": "REPORTED", "home": [], "away": []},
           "historical_matches": [{"date": "2026-10-18", "league": "Test League", "home_team": "Home", "away_team": "Other", "home_goals": 1, "away_goals": 0}],
           "sources": [], "evidence": {}, "market_quotes": {"1x2": [], "asian_handicap": [], "totals": []}}
    urls = {"official": "https://example.com/fixture", "markets": "https://example.org/quotes", "forecast": "https://example.net/forecast"}
    for source_id, url in urls.items():
        row["sources"].append({"source_id": source_id, "provider_id": source_id, "independence_group": source_id,
                               "url": url, "retrieved_at_utc": "2026-10-19T10:56:00Z",
                               "source_type": "official" if source_id == "official" else "provider"})
    for market in row["market_quotes"]:
        for name in POLICY["allowed_bookmakers"]:
            quote = {"match_id": row["match_id"], "bookmaker_id": name, "market": market,
                     "period": "full_time", "odds_format": "decimal", "source_url": urls["markets"],
                     "observed_at_utc": "2026-10-19T10:55:00Z", "retrieved_at_utc": "2026-10-19T10:56:00Z"}
            if market == "1x2":
                quote.update(home=2.1, draw=3.2, away=3.6)
            elif market == "asian_handicap":
                quote.update(line=-.25, line_basis="home", home_odds=1.95, away_odds=1.91)
            else:
                quote.update(line=2.5, over_odds=1.9, under_odds=1.95)
            row["market_quotes"][market].append(quote)
    source_for = {"fixture": "official", "xg": "forecast", "historical_matches": "forecast",
                  "lineups": "official", "injuries": "official"}
    for field in ("fixture", "odds_1x2", "xg", "asian_handicap", "totals", "lineups", "injuries", "historical_matches", "market_quotes"):
        row["evidence"][field] = {"source_id": source_for.get(field, "markets"),
                                  "observed_at_utc": "2026-10-19T10:55:00Z",
                                  "retrieved_at_utc": "2026-10-19T10:56:00Z"}
    row["evidence"]["xg"]["kind"] = "prematch_forecast"
    rehash(row)
    return row
