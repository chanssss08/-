# M100 durable original ESPN postmatch source bytes

## Why this upgrade is necessary

On 2026-10-25 the current research scorecard temporarily fell from **15**
to **12** internally scored, with three previously observed results
not confirmed by a fresh ESPN fetch. A subsequent run restored 15/34 and
persisted **15 compact first-scored result references**. That preserved
the score and SHA-256 strings but *not* the actual HTTP response bytes:
the full original native scoreboard and raw receipt were held in 90-day
GitHub Actions artifacts, which could expire.

## What the new collector saves

`scripts/m100_durable_espn_postmatch_bytes.py` verifies **the exact original
first-scored source**, not a convenient new response:

1. Require an original earliest-frozen ESPN fixture in the registered
   `m100-forward-xg-research-<run_id>` artifact. Match its index SHA-256
   and original frozen manifest SHA-256 and rerun the research archive audit.
2. Recover the **first scoring workflow's** original
   `m100-real-postmatch-<workflow_run_id>` artifact when it is not part of
   the current job. The same first capture may already be in the current
   work tree when it is a newly-scored game.
3. Find the exact original `response.bin` and `receipt.json` pair
   whose **raw bytes** separately match the source and receipt digests
   in the append-only earliest frozen score ledger.
4. Re-run the strict `extract_espn_outcome.extract` against the original
   frozen fixture's ESPN team ID, team names, competition, ESPN match ID
   and original kickoff. Enforce genuine 90-minute (period 2) ESPN
   full-time status and exact saved result, not a normalized or guessed
   score.
5. Retain byte-for-byte complete originals as deterministic gzip streams
   base64-encoded for git:
   `data/matches/m100_espn_original_postmatch/response/<sha256>.gz.b64`
   and
   `data/matches/m100_espn_original_postmatch/receipt/<sha256>.gz.b64`.
   Multiple fixture proofs of the same original response share one
   content-addressed file; receipt hashes are kept separately.
6. Publish a fixture-indexed,
   `data/matches/m100_durable_espn_source_index.json` inventory
   bound to the original earliest-frozen research score record hash.
   Missing source artifacts remain missing rather than reconstructed.
7. Re-validate every committed file by byte-exact bounded gzip decode,
   SHA-256, source/receipt consistency and first-score ledger binding
   in the M99 release gate, without requiring network access.

The future scheduled postmatch workflow first fetches prior original
workflow artifacts when available, verifies and writes the durable files
**before** publishing the latest scorecard. Any SHA conflict, forged
original frozen identity or improperly altered historical payload
fails the gate. No original provider file is overwritten; new source
proofs are append-only.

## Initial 15-match recovery completed, 2026-10-25

The first persistent archive migration is now complete on the main branch.
The original postmatch artifact `m100-real-postmatch-40158410733` and its
earliest frozen-run artifact were recovered while still within the 90-day
retention window. Every one of the 15 earliest-frozen scored fixtures was
matched to the exact raw response and exact receipt bytes recorded by the
first-score ledger. The response bodies were re-parsed against the original
ESPN event ID, competition, home/away team IDs and kickoff, with a period-2
full-time status and score equal to the recorded 90-minute outcome.

The persistent inventory now has **15 fixture references, 7 unique raw
response files and 7 unique raw receipt files** (14 content-addressed files).
The source archive validator reported 15/15 retained, zero missing original
files, and zero production-ready claims. The main-branch commit is
`c617057`.

The initial migration had a real automation defect: the workflow wrote the
run-ID list with a literal backslash-n, and the shell loop silently skipped
the unterminated final line. PR #102 fixed this using actual newline
characters and a defensive shell read; it also added a fail-closed archive
completeness gate. The successful run now proves that all 15 cases and 14
unique source files were actually committed, rather than merely proving the
new code passes tests.

## What this does not establish

The bytes in the archive are **locally captured ESPN replies**, and both
the local capture time and the ESPN response fields remain unauthenticated
by an independent, trusted time witness. Saving source bytes into git
does not turn them into upstream-signed official results, independently
validated outcomes, or a true untouched out-of-sample holdout. Moreover,
the full original *frozen model inputs* are still in their own workflow
artifacts unless separately saved.

When a first-scored response is inaccessible or has expired, the
archiver records a distinct missing source case. A later ESPN response,
even with the same result but a different first SHA-256, **cannot**
retroactively fill the missing original bytes. The existing first-score
reference and any unverified outcome remain separate.

The archive is for internal longitudinal research. It does not change
the xG model or probabilities, create bookmaker odds, promote the
official M100 accuracy result, or open the production gate.
