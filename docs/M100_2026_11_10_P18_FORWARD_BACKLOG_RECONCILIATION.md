# M100 P1.8 — earliest-freeze full registry versus stale result evidence

## Concrete problem found in the REAL repository metadata

Previously published lifecycle, health and calibration JSON files described
**34 distinct earliest-frozen fixtures**, of which **15** had internally
recalculated research scores and **19** were unresolved. These are
**not** production-authorized accuracy records.

On 2026-11-10, inspection of the latest connected GitHub registry shows
**15 freeze runs with 50 distinct original match IDs**, not 34.
The additional **16** IDs entered the registry in the 2026-11-01 runs
but were absent from the older lifecycle report, which was evaluated
**2026-10-25 07:38 UTC**.

The old lifecycle marks 19 fixtures as \`NOT_KICKED_OFF\`, but every one
has its original declared kickoff plus two-hour recheck threshold
**before** the fixed inspection time **2026-11-10 10:10 UTC**.
Thus **19 are due for a NEW original-scoreboard source attempt**.
Being due for a source recheck does **NOT** prove a result or
allow using a guessed score. The other **16** fixtures require recovering
their earliest original freeze and kickoff evidence before assigning
lifecycle status.

The arithmetic is:

| Unique registry cohort | Count |
| --- | ---: |
| Current distinct earliest-frozen fixtures | 50 |
| Previously internally scored, unauthenticated | 15 |
| Old pending cases now due for source recheck | 19 |
| New registry cases absent from old lifecycle | 16 |
| No NEW source-verified result in this inspection | 35 |

Cross-checks were performed against the five existing GitHub JSON
artifacts; existing confirmed-case log loss and Brier formulas were
recomputed solely as **internal consistency checks**, not published
as partial accuracy. The separate immutable metadata-only diagnostic
is \`data/matches/m100_p18_forward_recovery_snapshot_20261110.json\`.
It retains the exact snapshot input GitHub blob hashes and the 19
due IDs and 16 missing IDs.

## Code completed

New \`scripts/m100_p18_forward_backlog_gate.py\`:

- Walks **all** registry runs chronologically, assigning each distinct
  fixture to the **earliest** freeze, never its most successful later run.
- Compares the current full registry to the old lifecycle, old cohort
  health and calibration, and the 15 first confirmed research references.
- Fails closed on duplicates, wrong original run owners, inconsistent
  counts, promoted research status, impossible kickoff+two-hour timestamps,
  missing original case references and altered result/probability arithmetic.
- Converts the past **eligibility for a recheck** to an explicit source
  acquisition queue, leaving the earlier \`NOT_KICKED_OFF\` label unchanged
  as historical evidence. A new kickoff is NEVER invented for uncovered
  registry IDs.
- Reports current total denominator, old scored, due-to-recheck,
  unknown-kickoff original-freeze recoveries, raw-source blockers,
  and suppresses ALL aggregate accuracy and profitability metrics.
- Uses only Python standard library, deterministic explicit \`--as-of-utc\`,
  and immutable new JSON report paths. It never uses GitHub Actions,
  lineups, synthetic xG, live tuning or odds projections.

Ten local synthetic regression scenarios executed and passed against
the exact new Python helper (10/10). **The complete private GitHub checkout
unit suite and fresh real ESPN source capture were not executed here.**
A metadata-only GitHub reconciliation is not the same thing as the
new Python verifier running over mounted original response bodies.

## Direct Windows usage (no GitHub Actions)

From the root of a full updated Windows checkout:

\`\`\`bat
python -m unittest discover -s tests -p "test_m100_p18_forward_backlog_gate.py" -v
python scripts/m100_p18_forward_backlog_gate.py --data-root data/matches --as-of-utc 2026-11-10T10:10:00Z --output data/matches/m100_p18_local_registry_recheck_20261110.json
\`\`\`

For a different date, pass an actual timezone-aware ISO timestamp
and a fresh output filename. Review \`due_rechecks\` and
\`untracked_original_freezes\`. When the **actual earliest-frozen**
local source run directories are available, the existing
\`scripts/m100_windows_postmatch_runner.py\` can capture and audit new
original ESPN bytes on Windows into a separate new output directory.
Do not replace a missing earliest frozen run with a later forecast,
and do not claim a source score from the metadata-only snapshot.

## Release gate

No source-clock authentication, bookmaker opening/latest independent
market verification, full oldest-owner outcome verification, untouched
forward holdout or validated predictive improvement has been achieved.
Keep \`NO_CALL\`, \`production_ready=False\` and original model
coefficients unchanged. The next real dependency is obtaining the
earliest-frozen original source evidence for all **35** still unverified
registry cases, not building another cherry-picked historical sample.
