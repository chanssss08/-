# Preserve historical odds when a source import fails

The 2026-10-19 main-branch import completed with exit code 0 despite a timeout
fetching the 2024-25 Spain CSV. The committed structural audit reports 39/40
sources and 13,904 odds records. A green job was therefore not evidence of a
complete archive: publishing only successful downloads removed prior coverage.

The importer now retries transient network/read errors up to three attempts,
with one- and two-second waits. HTTP 408/429/500/502/503/504 are retryable; other
HTTP errors fail immediately. If any configured source remains unavailable or
contains no usable 1X2 rows, the run exits nonzero before writing the archive or
manifest and prints failed-source details. Duplicate odds IDs also prevent
publication rather than creating contradictory source/dataset counts.

The writing workflow is restricted to the main branch, including manual runs.
Developer branches retain read-only PR regression jobs. Checkout fetches full
history, targets main explicitly and uses fast-forward-only synchronization
before importing, avoiding shallow-clone add/add conflicts on branch rebases.
The existing shared writer queue still serializes report commits.

Tests exercise failed/empty sources, duplicate IDs, complete-source publication,
transient recovery, retry exhaustion and nonretryable HTTP errors. They assert
that both existing files remain byte-for-byte unchanged on incomplete imports.

Limits: all configured files being present does not prove complete fixture
coverage within each CSV. This guard does not make the two output files a
transaction across disk failures, restore already missing rows, or prove quote
timestamps. The affected season still needs a complete reimport and downstream
report rebuild after this fix is merged.
