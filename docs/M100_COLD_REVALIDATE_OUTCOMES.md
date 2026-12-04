# M100 cold-revalidation of original 90-minute results

**Purpose:** detect a source/fixture inconsistency even when the response,
receipt and first-score ledger all have internally matching SHA-256 fields.

The new `scripts/m100_cold_revalidate_outcomes.py` independently reloads
the complete original M100 earliest-freeze archive and the first-scored
original ESPN response/receipt archive from *committed local Git files*,
without requesting a current ESPN result or re-downloading expiring
GitHub Actions artifacts.

For every first-scored match, it:

1. Validates the original earliest-run registry, 34 frozen bundle hashes
   and all first-scored provider response and receipt file hashes.
2. Requires the original postmatch result's match ID, earliest run,
   registered run index and original manifest SHA to agree with the
   **earliest frozen input**, not any later re-forecast.
3. Re-extracts the **original provider-form ESPN HTTP body** and receipt
   against the saved pre-match ESPN event ID, competition, home/away
   team IDs and names, and kickoff, including period-2 full-time status.
4. Checks the extracted score and regulation-time 1X2 direction against the
   permanently stored first result; conflicts block the audit.
5. Distinguishes the scored first references from all frozen fixtures
   with no retained result; it never substitutes a score for an upcoming
   or missing event and never publishes partial-cohort accuracy.

The M99 release gate and automated M100 postmatch publisher both run this
cold audit. The postmatch publisher must pass before changing the research
status on `main`.

The baseline cohort is 34 earliest-frozen fixtures, with 15
first-scored original results and 19 without original results as of
2026-10-25. These counts are **research evidence coverage, not forecast
accuracy**. Source identity, upstream ESPN clocks, historic bookmaker
quotes and independent forward-test registration remain unauthenticated.
`official_accuracy_authorized: false` and `production_ready: false`.


## Independent offline original-artifact check (2026-10-25)

The check was performed on retained original **GitHub Actions ZIP bytes**,
without re-querying the publisher or relying on a regenerated scoreboard.
These are separate from the committed gzip/base64 duplicate inventory.

- Original earliest freeze artifact: `m100-forward-xg-research-39982369730.zip`;
  original frozen index SHA-256:
  `7b613a859a7923574543351ed6a83c8995801895b5717250526c75d68d4d14ec`.
- First-result evidence artifact:
  `m100-real-postmatch-40158410733.zip`; original per-run native result
  review SHA-256:
  `c2843e4ad8ac0afaf108a919e32ff9994a6c398a8aba083da849f3fc1a6ac40c`.
- Independently extracted **15/15** first-scored regulation-time outcomes from
  exact original ESPN `response.bin` and `receipt.json` file pairs.
  Both native file SHA-256 digests matched the original immutable review.
  Original frozen index, manifest, frozen match ID, league, team ID/name,
  kickoff, provider event ID, period-2 full-time status, home/away goals
  all matched. There were 7 unique response bodies and 7 unique receipts.
- Independent negative fixture: a real provider-form 2–3 result was changed
  to 9–3, with its response and receipt hashes updated together. The
  original native extractor produced the changed 9–3 goals, which the
  immutable first-scored 2–3 ledger rejects; hash-only checks would not
  establish the original score.

**CI exception:** the GitHub Actions workflow jobs for PR #108 failed before
the runner executed any testing steps (including after retry). Therefore the
normal full-suite GitHub CI outcome remains **not passed**, and offline
artifact validation is NOT claimed to be a replacement for a complete
CI regression run. This statement must remain visible until CI is
restored and the workflow succeeds. Source/publisher independence and
production release remain unverified.


## New integrity invariant: probabilities must be frozen pre-match

The original 1X2 probabilities used when a postmatch case was first scored
must match **byte-decoded** `prediction.json.research_forecast.probabilities`
from the earliest immutable source bundle, and must also agree with
`research_forecast.structural.probabilities`. Neither the score ledger
nor the newly recalculated checksum is the source of truth for probabilities.
This guards against changing the probability vector (and therefore Brier,
log-loss, and apparent top-choice accuracy) after seeing actual outcomes.

An offline comparison of the 15 originally scored fixtures against the
original `m100-forward-xg-research-39982369730` freeze artifact found
**15/15 identical frozen 1X2 vectors and structural vectors**, with no
probability mismatches. A regression additionally recomputes all internal
first-score ledger digests after forging a legal 1X2 vector; the new cold
audit must reject this case against the untouched original prediction.

This check is a model-data integrity control, not a claim that 1X2
probabilities are properly calibrated, source times are independently
witnessed, or the model has improved accuracy. The official release gate
remains closed.
