# M100 P0 — real bookmaker price candidate capture

`scripts/m100_forward_market_ledger.py` now reads **original ESPN capture
bytes** from the scheduled fixture workflow, after the all-captures SHA-256
audit. It re-runs the ESPN parser and copies only extracted full source
market records connected to the exact fixture ID, team IDs, competition,
kickoff, source-body digest and capture reference.

For each bookmaker provider (as exposed by ESPN) and market, it records
paired decimal prices, source-side line labels, original JSON pointers,
the source reference and the **local HTTP receipt time**. The original
ESPN `close` label is retained only as a literal field name; it is *not*
an actual verified market close. Bookmaker quote time, 90-minute market
period, upstream provider independence, certified opening/latest history,
CLV and production eligibility remain **unverified**.

The scheduled main-branch fixture collector appends uniquely hashed
observations to `data/matches/m100_forward_market_observation_ledger.json`,
rejects modified/duplicated previous observations, and publishes this
ledger alongside the source fixture index and original-byte audit.
Missing/tampered original captures, mismatched receipt hashes, wrong teams
or a modified existing ledger fail closed and prevent index publication.

This is an operational collection path for actual, locally captured market
price candidates, not a multi-company authenticated opening/instant odds
database. Count and evidence coverage are read from the actual committed
ledger and freshly recomputed CI audit; never assume every scheduled fixture
has two observations. Historical untimestamped 14,284 odds rows remain
**not verified** for opening/closing movement. Original raw captures are GitHub
workflow artifacts with 90-day retention, not durable authenticated archives.

## New: locally observed market price/line changes

`scripts/m100_forward_market_movement_audit.py` verifies each committed
observation's content digest, unique capture identity, consistent fixture
identity, receipt strictly before kickoff, valid decimal market prices,
and matching opposite handicap / totals side lines. It groups by exact
fixture ID, exposed bookmaker provider ID and market type:

- A group with one capture is **not** treated as a zero-change observation.
- A group with two or more distinct receipt times reports earliest and latest
  **locally captured** prices, price differences and main side-line difference.
- Differing snapshot times that reuse the same capture directory are rejected.
  Same-time repeats, conflicting fixture identity, inconsistent source
  references, timestamp changes or forged eligibility flags are rejected.
- Results never call local receipts bookmaker observation timestamps, or
  imply an official opening price, certified live price or market close.
  All comparisons are ESPN single-aggregator diagnostics; even two named
  providers from ESPN do not prove independent feeds.
- The audit checks saved observation digests; it does **not** re-open the
  90-day original HTTP response files. Those are verified separately during
  acquisition before appending the ledger. A recomputed digest alone is not
  publisher identity authentication.

The M99 release evidence workflow executes the script on the real committed
forward market ledger, preserves the result in
`data/matches/m100_forward_market_movement_audit.json` as an Actions
artifact, and the forward capture workflow also checks it **before**
publishing fresh observations to main. Failures stop publication; successful
research-only audits do not open M100's production gate.


Further work: find a legally accessible second independently sourced
bookmaker feed with documented provider observation times and full-time
market periods, capture repeated same-bookmaker prices, verify multiple
independent bookmaker histories on each fixture, then run same-line
1X2/AH/O-U timeline audits. No betting value is implied.

## Forward-model freeze time vs market receipt time (new)

`scripts/m100_forward_market_asof_audit.py` reads the immutable research
forecast index and the accumulated market observation ledger. The module
rechecks the entire ledger's structural integrity, each frozen fixture ID and
declared kickoff, and enforces:

- The declared research freeze timestamp is strictly **before kickoff**.
- A local market receipt **later than the frozen forecast time** is counted
  as excluded but cannot enter the historical as-of market context for that
  prediction, even if it refers to the same fixture/bookmaker.
- Only a same-fixture, same-market, same-source-exposed provider's **latest
  local capture no later than freeze** is shown as descriptive market context.
  A fixture with no qualifying capture is marked `NO_MARKET_OBSERVATION_AVAILABLE_AT_FREEZE`,
  not assigned a fictitious opening/current price or probability.
- The frozen research forecast is not recalculated, market-blended, calibrated
  or retroactively re-labelled after a later quote arrives.
- Captured ESPN `close` values remain local aggregate snapshots, not
  independently verified bookmaker opening/closing odds. A declared freeze
  timestamp and a local receipt are not externally attested clocks.

The M99 release evidence workflow reproduces the as-of report from the
committed ledger and latest research-freeze index. The forward xG freeze
workflow must separately pass the same time-cutoff check on **its newly
generated** research index before publishing it to `main`. The evidence
report and raw hash bindings are retained as artifacts. Nothing about these
extra integrity checks promotes the M100 research engine to production or
makes the calendar replay an untouched independent holdout.
