# Injury endpoint coverage

HTTP success is transport success, not verified player availability. The forward injury capture summary now exposes `payload_state_counts` and `teams_requiring_additional_evidence` (including failed captures).

| State | Observed body | Meaning |
| --- | --- | --- |
| EMPTY_RESPONSE | `{}` or `[]` | No usable content returned |
| DECLARED_EMPTY_INJURIES_UNVERIFIED | Object with empty `injuries` list | Provider declaration only; completeness unverified |
| NONEMPTY_UNREVIEWED_PAYLOAD | Other object/list | Content retained, semantics unreviewed; can include error metadata |

All states retain zero verified player injury records, require additional evidence, and set `absence_of_injuries_established=false`. Scalar JSON is rejected. Raw receipts and bytes remain preserved. None of these states establishes a healthy squad or changes forecast probabilities. Starting lineups remain excluded.

Next evidence work requires dated reports, explicit player/team identity, completeness review and fitted effects or validated ablation. Historical captures must never be backdated to qualify as prematch evidence.

Validation: `python -m unittest discover -s tests -p '*injury*.py' -v`. Test receipts use exact UTF-8 bytes to preserve the receipt hash contract on Windows and Linux.
