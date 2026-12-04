# M100: First-Confirmed Prospective Score Evidence Retention

## Problem identified, 2026-10-25

The latest committed M100 scorecard regressed from **15** internally scored
fixtures to **12** on 2026-10-25. The original 34 earliest-frozen fixtures
still exist. In the latest run, 19 were not yet kicked off, 12 were scored
from that run's ESPN captures and 3 had
`90MIN_FINAL_SOURCE_NOT_CONFIRMED` due to the current ESPN result re-fetch.
A current missing result is NOT proof the original fixture was a loss or
proof that a previously published source-bound score was fictitious.

Previously, the retrospective job overwrote
`data/matches/m100_real_postmatch_latest.json` after each successful
acquisition. Prior original provider response bytes remained only in
GitHub Actions workflow artifacts, which expire after **90 days**.

## What is now retained in Git history

`scripts/m100_first_confirmed_outcome_ledger.py` creates and validates
`data/matches/m100_forward_first_confirmed_scores.json`, preserving one
first internally consistent research outcome **per earliest registered
freeze and distinct ESPN match ID**. No later freeze can substitute.

For each first accepted result, retain:

- Exact original registered freeze run ID, index SHA-256 and frozen manifest SHA;
- 90-minute final score, direction and the original frozen H/D/A probability
  triple (unchanged, with mathematically recalculated score);
- Original ESPN scoreboard response SHA-256, response receipt SHA-256 and
  original postmatch review file SHA-256;
- GitHub Actions run ID in which the score was first retained;
- Independently recomputable canonical research record digest.

When a later ESPN re-fetch no longer verifies a fixture, the previous
case remains in this persistent **historical reference ledger** and its
status explicitly counts as `previously_recorded_not_reconfirmed_in_current_review`.
It is **not** added to the new current run's verified cases and does not
reopen any summary accuracy metric.

A new result that changes the first recorded full-time score, frozen
probabilities or earliest original manifest/index is a hard conflict and
blocks publication rather than silently overwriting or redefining the
historical result. A second agreeing capture with a different ESPN response
SHA is permitted but does not replace the first recorded source hash.

The existing release evidence workflow also validates all stored records
against the current research run registry and archived score formulas. It
rejects duplicate fixtures, modified record digests, unsupported publisher
authenticity or production claims.

## Important limitations

**The original ESPN HTTP response bytes are NOT copied into this JSON
ledger.** A SHA-256 fingerprint, normalized score and fixture identifier
do not prove that the upstream provider really published a result at the
stated time. The complete raw capture remains in a 90-day GitHub Actions
artifact and may expire; source-level revalidation will then require
recovering the same raw bytes from an authorized source.

The first ledger is empty until a successfully executed main-branch
postmatch review publishes its first batch. Previous 15-scored snapshots
cannot be reconstructed from the current compact 12-scored report alone,
and missing original cases must not be invented. Future ingestion can
recover earlier scores if their original 90-day artifacts are accessible.

This is **not** a new official accuracy sample, an authenticated
out-of-sample backtest, automatic training, a true closing odds collection
or a frozen M100 production release. No archived model probabilities or
weights are modified, and `production_ready` remains false.
