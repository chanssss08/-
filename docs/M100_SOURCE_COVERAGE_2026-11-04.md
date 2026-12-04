# M100 source coverage checkpoint — 2026-11-04 07:15 UTC

**Scope:** the *latest committed ESPN fixture-index batch* with 31 distinct
fixtures, captured 2026-11-01 08:54 UTC. It is NOT today's fixture slate,
nor the earlier independent 34-match frozen prospective research cohort.
Every match in this batch has already reached its scheduled kickoff as of
this report. This checkpoint does not score results or authorize betting calls.

## Cross-file provenance audit

Five committed JSON sources have been reconciled on fixture IDs, kickoff,
ESPN home/away team IDs, original index SHA-256, local quote capture times,
and research-only production flags:

- `m100_forward_fixture_index.json`
- `m100_forward_frozen_research_index.json`
- `m100_forward_market_observation_ledger.json`
- `m100_forward_injury_capture_summary.json`
- `m100_forward_fixture_raw_audit.json`

The original fixture-index byte SHA-256 is
`22e132f5616a50696d52d7a893bda1e9a5f30b35a4831efe782ad9f38d6e38d0`.
All four companion documents pin that identical source-index digest.
The audited original-capture index reports 36 retained source receipts for
31 fixtures; **this checkpoint does not re-open their archived original HTTP
responses**, and must not be described as upstream publisher authentication.
See
`data/matches/m100_source_coverage_snapshot_2026-11-04.json` for independently
recounted group and market coverage.

## Real data coverage of the same 31 fixtures

| Dimension | Count | Interpretation |
| --- | ---: | --- |
| Fixtures observed | 31 | 31 ESPN identities; latest fixture index is now stale |
| Historical-xG research forecasts frozen | 16 | **16 / 31** research-only; independent calibration not certified |
| Fixtures lacking an eligible xG research freeze | 15 | Missing dimensions cannot be filled with averages |
| Research blocked because league absent from xG archive | 10 | All 4 Dutch + all 6 Portuguese fixtures |
| Research blocked due to insufficient measured xG history | 3 | Need evidence for current-season observations |
| Research blocked by ambiguous/current-season club mapping | 2 | Must verify actual provider-to-provider club identity |
| ESPN locally captured moneyline candidates | 30 fixtures | Quote publisher/period not independently authenticated |
| ESPN locally captured handicap candidates | 30 fixtures | Not verified opening/latest bookmaker handicap prices |
| ESPN locally captured total-goals candidates | 30 fixtures | Not verified opening/latest total lines |
| Fixtures with all three local quote types | 30 | 180 individual pre-kickoff local observation records across those fixtures |
| Injury source HTTP responses captured | 24 | All 24 returned empty payloads; **zero verified player injury records** |
| Fixtures still future at this audit cutoff | 0 | Must capture a NEW fixture batch before live pre-match scoring |

### By competition

| ESPN league code | Fixture count | Frozen measured-xG research | Three local quote types |
| --- | ---: | ---: | ---: |
| eng.1 | 2 | 2 | 2 |
| esp.1 | 5 | 3 | 5 |
| fra.1 | 5 | 5 | 5 |
| ger.1 | 2 | 1 | 1 |
| ita.1 | 7 | 5 | 7 |
| ned.1 | 4 | 0 | 4 |
| por.1 | 6 | 0 | 6 |
| **Total** | **31** | **16** | **30** |

The underlying Understat historical manifest contains 14,635 imported measured
xG fixture rows across five top-flight leagues. It cannot automatically supply
Dutch or Portuguese top-flight xG. Real new-provider measured xG, source-body
hashes and available-before-analysis timestamps are needed before those
10 fixtures can enter this measured-xG research engine.

**Market warning:** ESPN's locally observed price candidates are a
single-aggregator view. Labels such as `close` in JSON do **not** prove
genuine closing prices or bookmaker time; current independent opening/latest
bookmaker coverage is still **unverified**, not 30/31 certified.

**Injury warning:** an empty endpoint is not evidence a squad has zero
injuries. Starting-lineup dependency remains removed.

## Do not merge the prospective outcome denominators

The previously reported *separate* earliest-freeze prospective cohort has
34 distinct fixtures, with 15 original-score evidence cases reverified and
19 unresolved as of its last recorded review. Those 15 scores are not counted
in the 31-fixture source coverage above. Even its partial proper-score
research numbers are not official performance/ROI or a permitted model tuning
dataset.

## Reproduce offline on Windows

From the repository root, with Python installed:

~~~powershell
python scripts/m100_source_coverage_audit.py --as-of 2026-11-04T07:15:00Z --output reports/m100_source_coverage_20261104.json
python scripts/m100_schedule_offline_acceptance.py --report reports/m100_schedule_acceptance_20261104.json
~~~

The first command computes SHA-256 on the original current JSON bytes and
rejects mismatched same-fixture join keys, stale reason summaries,
post-kickoff quote receipts, false injury capture counts or invented release
claims. The second runs offline software regressions; it does not fetch live
data or certify predictive success. Neither command overwrites a previous
report.

GitHub Actions runs observed on 2026-11-04 were marked failure within
seconds, with unavailable job-step logs. CI success is **not** claimed;
the exact billing/runner/configuration cause is **unverified**. The Windows
offline checks exist to keep code verification possible without paying for
additional hosted CI usage.

## Prioritized unresolved gates

1. Refresh the prospective fixture source index so future matches exist.
2. Acquire genuine Dutch/Portuguese measured xG from a permitted provider,
   and confirm the 5 other missing xG/club identity cases; never impute.
3. Obtain multiple major bookmakers' time-authenticated opening and later
   1X2/AH/OU quotes; do not promote the existing ESPN local aggregator.
4. Fill missing original full-time outcome receipts in the **distinct**
   frozen prospective cohort and independently authenticate pre-match clocks.
5. Run fixed-cohort, same-fixture xG/fixture-fatigue ablations before any
   new coefficient or M100 production promotion.

**State:** source coverage accounted for; **M100 production remains closed**.
No starting XI inputs, no retrospective reconstruction masquerading as a
frozen live forecast, and no claim of newly improved win accuracy.
