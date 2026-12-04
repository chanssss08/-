# Strict pre-match entry (M99.7.12)

`engine.analyze` now validates the supplied pre-match evidence before invoking
the calculation core. This is a breaking change for callers previously passing
only teams, odds and goal forecasts. Such records return
`BLOCKED_PREMATCH_INPUTS`, `NO_CALL` and null probabilities.

## Calling the entry

```python
from engine import analyze

result = analyze(
    record,
    analysis_at_utc="2026-10-19T11:00:00Z",
    market_policy=policy,
)
```

The cutoff must be explicit and strictly before kickoff. `MODEL.predict` accepts
an envelope with `match`, `analysis_at_utc` and `market_policy`. The command line
uses the same envelope:

```text
python analyze_prematch.py --input envelope.json
```

Exit codes: 0 means the supplied record passed the gate; 1 means blocked;
2 means an input file or JSON error. Code 0 does not mean production approval.

## Evidence contract

The record requires fixture identity, decimal full-time 1X2 odds, pre-match
forecast goal means, home-basis Asian handicap, totals, explicitly reported injury lists, prior match history, and market
quotes. Missing data must remain missing; do not invent empty injury reports.

`sources` declares provider identity, upstream independence group, URL and
retrieval time. `evidence` binds these eight required fields:

`fixture`, `odds_1x2`, `xg`, `asian_handicap`, `totals`,
`injuries`, `historical_matches`, `market_quotes`.

`lineups` is an **optional ninth field**. Omit both the field and its binding
when unavailable; the match itself must still be analyzed if all required
evidence passes. If lineups are supplied, they must pass the official XI checks.
An omitted lineup must never be replaced with a fabricated empty or official XI.

Each supplied field binding includes a source ID, observation/retrieval times and `value_sha256`.
Use `prematch_contract.evidence_sha256` on the exact value, not raw HTML.
Fixture hashing covers match ID, competition, both teams and UTC kickoff;
xG hashing covers `{"home": xg_home, "away": xg_away}`. Other bindings hash their
corresponding record field. Hashes detect value mismatches; they do not
authenticate a publisher or prove when evidence existed.

Forecast evidence uses `kind: "prematch_forecast"`. Current-match measured xG
and final scores are not pre-match features. Source times must satisfy the
cutoff and freshness checks. Historical matches must precede the target date.
Official lineup records require eleven distinct players per team.

Market policy explicitly declares allowed bookmakers, reference bookmaker,
minimum bookmaker count and quote/feature age limits. All three markets must
pass their validators. Reference prices, lines, source and timestamps must
match their bound quotes. A different line or bookmaker cannot fill a missing
side of a quote.

`tests/prematch_fixtures.py` contains a complete **synthetic** example with
placeholder providers and URLs. It is a schema fixture, not usable match data
or independent provenance evidence.

## Interpreting a pass

`model_eligible` means record-level eligibility only. Provider groups and
official source labels are supplied declarations, not independently authenticated
credentials. Multiple domains do not prove independent upstream data.
`external_provenance_authenticated` and `production_ready` remain false.

The calculation remains a gated diagnostic core: goal forecasts and reference
1X2 odds drive probabilities. Lineups, injuries and history are required context
but do not reweight those probabilities. A passed record therefore does not
demonstrate a validated full-feature model or an untouched temporal holdout.

## Migrating diagnostics

For an intentional legacy diagnostic calculation, explicitly import
`engine.analyze_diagnostic`. It remains ineligible and not production-ready.
Do not silently fall back to it after strict validation fails. Existing
`model.analyze` callers also bypass the public record gate and must not be
used as the production entry.

Keep frozen predictions separate from post-match outcomes. Log original input,
cutoff, model revision and immutable evidence before kickoff. A retrospective
hash alone cannot certify that a prediction was published before the match.
