# M100 restore original earliest freezes after Actions expiry

## Gap and remedy

The M100 original forecast archive now contains **34/34 earliest-frozen
predictions** including the byte-exact input, output, manifest and model source
ZIP. However the scheduled postmatch collector still downloaded the
historical `m100-forward-xg-research-<run_id>` GitHub Actions artifact.
Those artifacts normally expire after **90 days**. Without an explicit
fallback, a missing original run was marked unreviewable even though its
original content-addressed forecast had been durably retained in Git.

`scripts/m100_restore_durable_frozen_run.py` now restores the **exact
registered earliest-run index** and each **earliest-owned** original forecast
from `data/matches/m100_durable_frozen_forecasts/` when the original
Actions artifact download fails. It does not restore later duplicate-only
re-forecasts as though they were the earlier prediction. Their absent
per-run duplicates may remain unscored; the independent unique-fixture
scorer permits only the earliest-owned case anyway.

The restoration starts by verifying the **full 34-match original
archive**, checks the registered run index SHA, reads each SHA-256 addressed
input, original prediction, manifest and source-code ZIP, reconstructs the
original `downloaded/<run_id>/freezes/m100-<id>/` layout in a temporary
directory, checks every reconstructed original archive, and moves it to
its destination only after all earliest-owned cases verify. It refuses to
overwrite existing downloads or previous restores.

The nightly postmatch workflow first tries the original historical
artifact; only on failure does it restore original bytes from Git. It
retains a per-run restoration audit under `postmatch/` and continues to
enforce the original index SHA and regulation-time ESPN capture checks.
If the durable archive is incomplete, the original index differs or a
freeze cannot be rebuilt, the affected run remains explicitly missing
and whole-cohort accuracy is still withheld.

The live-repository regression additionally rebuilds **all three original
owner runs containing the 34 earliest-frozen forecasts** from the
content-addressed archive; a synthetic test confirms the restored bundle
remains usable by the postmatch scorer. This is an archival
reproducibility mechanism, not an independently attested original model
timestamp or publisher.

## Limits

This is not an accuracy improvement, verified third-party ESPN source
attestation, bookmaker historical price archive, calibration release, or
M100 production approval. Production stays **closed**. The first-source
ESPN scoreboard response archive continues to be validated separately.
