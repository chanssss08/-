# Raw source acquisition

Capture provider responses before extracting football fields:

```text
python scripts/capture_source_snapshot.py --url https://provider.example/feed --provider-id provider-name --output-dir captures
```

Each successful capture creates a new directory with `response.bin` (exact
response bytes) and `receipt.json`. The receipt records the requested and final
URLs, HTTP status, selected response headers, actual local request/acquisition
times, body length and SHA-256. No credentials or cookies are recorded from
response headers. Do not put API tokens in the URL; this command does not redact
query parameters and is intended for public sources.

Only a complete nonempty HTTP 200 response within the byte limit is published.
Partial responses, errors and mismatched Content-Length fail. A staged directory
is renamed after both files are written. Repeated captures have distinct names;
existing receipts are not overwritten. This handles ordinary interrupted writes,
not guaranteed durability across power failure or a dishonest local clock.

The raw body may be a login page, bot challenge or stale content despite HTTP
200. Inspect its content and verify fixture identity before field extraction.
The tool does not bypass authentication or retry rate limits automatically.

## Timing and source interpretation

- Acquisition time proves only what the local program recorded receiving then.
  It is not a trusted external timestamp or publisher observation time.
- HTTP Date and Last-Modified remain untrusted response metadata. Neither becomes
  a quote timestamp, injury publication time or pre-match availability claim.
- Provider and optional upstream-group IDs are declarations. Separate sites or
  receipts do not establish upstream independence.
- `publisher_observed_at_utc` remains null. Production readiness, independent
  source verification and fixture identity verification remain false.
- A post-match capture cannot establish that the same content existed before
  kickoff. It must not be used to backdate an eligible forecast.

## Next ingestion step

An extractor must record the capture hash, extraction method/version, fixture
identity, exact extracted value, and any explicitly published field time.
Check source conflicts at the field level before constructing the public engine
envelope. Do not automatically copy acquisition time to `observed_at_utc`.
This collector supplies raw evidence storage; authenticated feeds, semantic
extraction, cross-source reconciliation and historical pre-match coverage remain
separate outstanding work.
