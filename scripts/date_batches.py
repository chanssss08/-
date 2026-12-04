"""Utilities for leakage-safe chronological backtests."""
from __future__ import annotations


def iter_date_batches(rows):
    """Yield (date, fixtures) in date order, keeping every same-day fixture together.

    Input rows are expected to contain an ISO-format 'date'. The caller must
    predict every fixture in a yielded batch before applying any outcomes from
    that batch to historical state.
    """
    rows_by_date = {}
    for row in rows:
        date = row["date"]
        rows_by_date.setdefault(date, []).append(row)
    for date in sorted(rows_by_date):
        yield date, rows_by_date[date]
