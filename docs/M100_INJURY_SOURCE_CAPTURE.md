# M100 P0 — injury evidence collection (without lineups)

The 8-hourly forward-fixture source workflow now attempts to capture original
ESPN team injury endpoint JSON for up to 24 **unique teams** in already
byte-audited upcoming fixtures. Requests are addressed by the league/provider
team ID in the fixture source, not by screenshot content or guessed names.

Each successful capture stores original `response.bin` and `receipt.json`,
URL, retrieval time and their SHA256 digests in a 90-day workflow artifact.
`data/matches/m100_forward_injury_capture_summary.json` is a research
source **collection** ledger, not injury counts.

Important distinctions:

- No starting lineup is requested, inferred, weighed or required.
- Missing, rate-limited, 404, empty or unparseable injury-source data are
  recorded as unavailable, **not** evidence of a fully fit squad and **not**
  a reason to discard the match.
- JSON shape, asserted injury state, player ID/season roster match,
  independent publisher identity and date of the clinical/team announcement
  have not been verified. Accordingly the model's validated injury-record
  count stays **zero**, and probability weights stay unchanged.
- The optional injury step uses `continue-on-error`; independent fixture
  byte auditing and market-ledger verification remain required for
  publication. Injury API outage cannot cancel the ordinary fixture
  acquisition.
- Actual source coverage is not asserted until the next real workflow
  execution finishes and the summary artifact can be inspected.

Next: determine which teams and seasons expose credible machine-readable
injury assertions, bind them to source excerpts and team rosters through the
existing `scripts/bind_player_availability.py`, and test injury effect
ablation on a truly predeclared untouched period. This cannot be replaced
with simulated injuries or manual player weights.
