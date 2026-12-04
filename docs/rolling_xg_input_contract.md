# Validated calendar and history contract for rolling xG

Rolling features now require real canonical YYYY-MM-DD calendar dates, nonempty
string league/team identifiers, different home/away teams, positive integer
window/minimum parameters and finite nonnegative xG. Timestamp strings are not
silently truncated; upstream must explicitly map timezone/event semantics to a
calendar date. Invalid containers/records return validation errors. League/team
history identity is trimmed and casefolded. Duplicate source match IDs and
canonical fixture identities are rejected.

Declared Understat source, source match ID and an HTTP(S) provenance link are
required rather than fabricated by assigning the source name to arbitrary input.
This does not authenticate the provider, resolve team aliases or attest actual
historical availability. Empty CLI input preserves any existing feature output.
Scaled means prevent finite histories from overflowing during summation.

The coverage audit shares these date/numeric/parameter rules, reports malformed
rows rather than crashing, excludes invalid and duplicate records from complete
coverage, and checks each team's counts against the history window and minimum.
Features below the minimum must be null; ready histories must have valid means.
Empty datasets cannot pass. Non-object records remain in total denominators and
the unknown-league diagnostic group, preserving visible input accounting.

The pre-existing target/same-day exclusion and chronological processing remain.
Same-day features are formed before any of that day's results enter history.
The output order still follows input order. Calendar ordering is not evidence
of verified pre-kickoff availability or of model integration.

Validation: 24 new tests cover invalid dates/types, history contracts, provenance,
duplicates, finite overflow, empty-output preservation and failed coverage.
The original builder reproduces regressions; all 248 repository tests and Python
compilation pass after the changes. Real archived xG is verified by the release
workflow before this change is merged.
