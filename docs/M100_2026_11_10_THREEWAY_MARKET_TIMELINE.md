# M100 — Three-way 1X2 bookmaker timeline correction (2026-11-10)

## Confirmed defect

Previously the direction-consensus summary of an observed 1X2 price history
used the first (home) decimal price change alone. This could label the market
UNCHANGED when the draw and away prices moved while the home price was fixed.
It could also call a margin/overround adjustment a directional change even
when the implied H/D/A proportions did not change.

## Research-only correction

The opening/latest observed audit now computes, **within each bookmaker and
the same full-time 1X2 contract**, normalized inverse-odds shares for all
three home/draw/away prices. The resulting signature contains the direction of
each class's relative implied share. It keeps the raw paired price changes
separately for inspection. It also checks for reversals in sampled intermediate
three-way probability profiles that raw price direction alone can conceal.

These are bookmaker quote-based normalized shares; they are **not** the
football model's calibrated prediction probabilities. No claim of certified
bookmaker opening, market close, upstream independence or profit is made.

The market quotes are *never* blended into the independent research xG
forecast in this audit. Existing 25% market feature cap and production
NO_CALL remain unchanged. Starting lineups are not used.

## Regression evidence and status

Five focused synthetic source-byte-bound regression cases are added
in `tests/test_m100_market_relative_1x2_movement.py`:
unchanged normalized distribution despite changed vig, changed draw/away
prices despite fixed home price, different bookmaker directions,
hidden normalized path reversal and normal complete three-way movement.

The three elementary math cases (relative margin invariance, fixed home price
with changed draw/away, and differing normalized three-way directions) were
also checked separately in a local isolated Python harness. This is
**not** a run of the full GitHub repository unittest suite, and it
establishes no historical prediction accuracy.

The previously existing PR #117 contains the earlier draft of the same
correction. The new patch is applied on the current main baseline and can be
reviewed independently.

## Important follow-up

Before treating market signal stability as a model quality feature, compare
same-company quote histories with sufficiently spaced authenticated receipts,
then perform time-out-of-sample testing of the independent xG forecast and
any later proposed market blend on the same fixture set. Do not use market
consensus as a synonym for the bookmaker's causal intent.
