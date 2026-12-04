# Strict pre-kickoff quote timestamp evidence

The historical odds quality audit previously chose the first truthy timestamp
alias and accepted quotes exactly at kickoff. Contradictory secondary aliases
could therefore be hidden by a valid earlier field. It now checks every
populated quote-time alias separately from every kickoff-time alias, normalizes
to UTC, and requires each alias group to agree. Null/blank optional aliases are
absent; malformed, timezone-naive, non-string or UTC-overflowing values reject
that group. Quote time must be strictly before kickoff, not equal.

The report records conflicting-alias rows, equality-at-kickoff rows and policy
`strictly_before_kickoff_consistent_aliases_v1`. The release gate requires this
policy plus explicit integer zero counts for both new failure categories; a
legacy report saying VERIFIED_PRE_KICKOFF is insufficient. Rebuild historical
quality audits before release evaluation after merging this change.

Timestamp fields are declared observation/kickoff aliases. Providers with
different meanings must map them explicitly upstream. Syntactic consistency
does not authenticate origin, establish historical availability, or add any
missing real timestamps. Missing-time archives remain NOT_VERIFIABLE.
