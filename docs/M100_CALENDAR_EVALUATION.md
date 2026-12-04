# M100.0.0 real-data calendar diagnostic

This is a research release, not production validation. All fixtures on a date
are predicted before that date enters later history. The numerical core is shared
with the strict research entry, but this replay does not attest historical receipt
times. Actual current acquisition timestamps are preserved. No tuning was performed
after examining these results; these periods are now inspected, not untouched.

450 completed EPL matches from Understat (2025-26 and early 2026-27), 330 eligible
predictions and 120 insufficient-history exclusions. Separate actual outcomes
are used for scoring only. Historical football-data odds match 280 fixtures by
explicit identities/date and actual score; missing/ambiguous matches are excluded.

| Cohort / method | Log loss | Multiclass Brier | Accuracy |
| --- | ---: | ---: | ---: |
| 330 model | 1.066272 | 0.642809 | 45.45% |
| 330 league-frequency baseline | 1.106115 | 0.671696 | 38.48% |
| 280 model | 1.064312 | 0.641581 | 45.71% |
| 280 market | 1.029990 | 0.621788 | 48.57% |

Lower log loss/Brier is better. The model improves on a simple baseline but is
worse than market on the common fixtures. Under-2.5 Brier: 0.253917; top-score
accuracy: 12.42%. These results do not establish betting value, ROI, calibration
or significance. Historical quote availability is unverified. No production gate
is opened. Injury/lineup effects and independent source authentication remain absent.

Local full regression: 382 tests passed on 2026-10-21 (Asia/Shanghai).

## Reproduction and integrity

`python scripts/evaluate_m100_calendar.py --history HISTORY_2025 HISTORY_2026 --market MARKET --output NEW_RESULT`

The raw captures are retained locally rather than committed as generated code.
The output contains per-case predictions, exclusions, calibration bins and input
hashes. Hashes establish byte identity, not historical availability.

| Artifact | SHA-256 |
| --- | --- |
| M100_真实历史日期递推评估.json | 80274bfc1a2a4e14ddeacc091c332fef735e8f0ca1f4cb9a48a314a326b7f8c8 |
| M100_2025英超历史及独立赛果_v2.json | c235e086281ff09c5fec7fde26d0a9ba5b6a3848fc8c772d96b2e952d57c37ea |
| M100_2026英超历史及独立赛果_v2.json | 53eba9a3d2ab48e48a01b1bfb0809e65d8a20374f4b2f71797b012731915b374 |
| M100_2025英超历史赔率_时间未验证.json | 556235d7fa39874de35d03a2996ffc800ad0410573c14f8374f571c808451a59 |
| historical_model.py | f074030fa002b4b564fef677bca55dc6c0bd7f8c2a92a84838db898273289ecd |
| evaluate_m100_calendar.py | 739cb235ebed25d7d797f30a62f9c53b7792de94a998e040f2b26b6fe2de0c22 |

Raw response SHA-256:

- Understat 2025: 9bc4dfd7129fb9ca4ef69fdd98f12587b75b107001bc51d7232015d8e39c138c
- Understat 2026: f918bea32e6edc3b58462691b3d66a4e46166fd6d7f118e6120be6ad4aea3e63
- football-data 2526: 3e3a8352f9ada6789c508d6ca184424421fed56a30400904a4a327c583407e62

These manual research artifacts are separate from the 16 reproducible integrated
repository reports and their generated build manifest.
