# M100 P0/P1 market timeline repair — 2026-10-27

## Confirmed defects

1. Previous price movement used only the **first and last** raw-byte quote
   for each bookmaker. A company path such as `2.30 → 1.70 → 2.20`
   was summarized as `FIRST_SIDE_PRICE_DOWN` and, if both companies
   did the same, `UNANIMOUS_OBSERVED` without disclosing the large
   rebound. Identical endpoints such as `2.30 → 1.60 → 2.30`
   were likewise indistinguishable from a genuinely unchanged market.
2. Cross-bookmaker movement consensus required only the **latest**
   observations to be approximately contemporaneous. Two companies
   whose *earliest* observations were several hours apart could be
   declared unanimous over non-comparable observation intervals.
3. Raw signed Asian-handicap changes such as home -0.25 → -0.50
   were presented as `LINE_DOWN`, which can be misread as an easing
   or weakening of the home handicap when the home cover condition
   has in fact grown stricter.

## Implemented

- `market_validation/opening_latest_audit.py` now records a
  `observed_path_diagnostics` object for each bookmaker: number of
  raw snapshots, observed main-line path, same-line price extrema,
  direction reversals, and hidden interior movement. Decimal prices on
  **different handicap or total-goal contracts are never mixed**.
- Market consensus is withheld as
  `WITHHELD_NONMONOTONIC_OBSERVED_PATH` when sampled price or
  main-line observations reverse direction. Per-bookmaker endpoint
  changes remain visible **as endpoint observations only**.
- Also withholds consensus as
  `WITHHELD_NONCONTEMPORANEOUS_BASELINES` when first observed
  timestamps differ by more than 3,600 seconds; an existing check
  separately withholds mismatched latest observations or main lines.
  Even if different bookmakers end on the same latest main quarter-line,
  they must have started on the same main line to claim a comparable move;
  `WITHHELD_DIFFERENT_EARLIEST_MAIN_LINES` makes that explicit.
- Adds `line_move_semantics` to distinguish
  `HOME_COVER_CONDITION_STRICTER`, `HOME_COVER_CONDITION_EASIER`,
  `TOTAL_GOALS_THRESHOLD_HIGHER` and
  `TOTAL_GOALS_THRESHOLD_LOWER` without changing signed raw deltas.
- All source bytes must still match their SHA-256 and quote values,
  declared provider identities remain unauthenticated, and observed
  prices must satisfy pre-kickoff time/cutoff validation.

## Reproducible synthetic cases (no live market claims)

| Case | Old consensus | New behavior |
|---|---|---|
| Both books: home 2.30 → 1.70 → 2.20 | UNANIMOUS_OBSERVED | WITHHELD_NONMONOTONIC_OBSERVED_PATH |
| Both books: home 2.30 → 1.60 → 2.30 | UNANIMOUS_OBSERVED (UNCHANGED endpoint) | Withheld, endpoint-hidden-movement flag |
| Total main line 2.5 → 3.0 → 2.5 | UNANIMOUS_OBSERVED (UNCHANGED endpoint) | Withheld, main-line reversal flag |
| Same latest, earliest observations many hours apart | UNANIMOUS_OBSERVED | WITHHELD_NONCONTEMPORANEOUS_BASELINES |
| Home handicap -0.25 → -0.50 | LINE_DOWN | Original signed delta retained; HOME_COVER_CONDITION_STRICTER added |
| Raw intermediate quote tampered | REJECT | REJECT retained |

## Validation and release scope

- A local extracted repository copy with **equivalent source changes**
  passed 86 targeted legacy/new tests across market timelines, line
  comparability, source-byte checks, engine boundaries and basic model
  entry. Compiled source also passed Python syntax checks.
- Ten adversarial reversal/misaligned-clock/handicap-sign tests were
  committed to `tests/test_m100_market_path_reversal.py`.
- The full local unittest discovery was attempted but exceeded the
  execution timeout; no full-suite pass is claimed.
- A complete pass of the **exact current GitHub remote tree** remains
  unverified and requires working GitHub Actions runners.
- Historical bookmaker identity, original publication clocks, independently
  sourced kickoff-time market availability, xG, injury inputs and official
  live predictive accuracy remain **unverified**.
- This changes no frozen predictions, no model xG weights, no 1X2
  probabilities, no betting returns, and no production gate.
  `NO_CALL` / `production_ready=false` remain in force.
