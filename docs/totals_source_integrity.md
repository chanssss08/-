# Keep both totals prices from the same source

The historical odds importer previously selected over and under prices separately.
When Avg supplied only one valid side, the importer could combine that side with
a B365 price and label the resulting pair as B365. This misrepresented provenance
and could affect the downstream over/under baseline.

The importer now selects a complete valid Avg pair first, otherwise a complete
valid B365 pair. If neither source has both sides, the totals field is null while
the fixture and other valid markets remain available. Output keys are unchanged.

Validation: the regression cases reproduce the mixed-source defect before the
fix and pass afterward, alongside existing importer tests. Existing historical
JSONL data is not rewritten by this change. Regenerate the archive from source
CSVs and rebuild its dependent audits/backtests before treating historical
totals outputs as corrected; this PR does not assert that regeneration occurred.

Run: `python -m unittest discover -s tests -p 'test_historical_odds.py' -v`.
