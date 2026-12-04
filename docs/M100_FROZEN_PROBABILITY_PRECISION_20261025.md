# M100 frozen 1X2 probability precision incident — 2026-10-25

## Cause verified from immutable research artifacts

Run `39982369730`, stored in GitHub Actions artifact
`m100-forward-xg-research-39982369730`, contained two valid archived
six-decimal triplets previously rejected as `invalid_frozen_three_way_probabilities`:

| ESPN fixture ID | H | D | A | Exact decimal sum |
|---|---:|---:|---:|---:|
| `espn:eng.1:401878768` | 0.563496 | 0.214276 | 0.222227 | 0.999999 |
| `espn:fra.1:401876427` | 0.511075 | 0.223248 | 0.265676 | 0.999999 |

The original frozen `manifest.json` SHA-256 values were checked against
their research-index bindings respectively:

- `7e191f69751cb44f20f0c798fc1259dc5ed258bb5fa12aa1b050f949b6689abb`
- `3d35a318dae40552940a3a2ad83cdc69e26ffbf86e796148bfcf42a34332fa71`

**Root cause:** the original score validation computed
`abs(sum(probs.values()) - 1) > 1e-6` in binary floating point. For a
decimal sum of `0.999999`, Python can produce a slightly larger-than-1e-6
error, rejecting a valid six-digit presentation. The raw model
probabilities were not corrupt or missing.

## Fix and freeze integrity

The earliest-freeze research scorer validates the original decimal JSON
values via `Decimal(str(p))` and accepts at most `0.0000015` absolute
mass discrepancy for a six-decimal 3-way vector. This bound is exactly the
maximum sum of three independent half-unit rounding errors. Higher
precision data keep the stricter 0.000001 bound. Missing, nonfinite,
out-of-range or genuinely wrong-mass vectors remain invalid. **No old
frozen probabilities are altered, renormalized or postdictively upgraded.**
Brier, log-loss and top-1 outcomes are still computed from the exact
original frozen six-decimal values.

For future research forecasts only, `model.from_score_matrix` conserves
one million six-decimal probability units by distributing residual units
according to the largest fractional remainders, using a deterministic H/D/A
tie order. The structural Poisson model, historical xG rates, feature
weights and goal-scoring distribution are unchanged. This prevents the
same representational mismatch from recurring in future freezes.

Regression tests include the original two archived vectors and hashes
as references, malformed mass beyond valid six-place rounding, true
out-of-range and nonfinite probabilities, deterministic rounding and
unchanged original-bundle scoring formulas.

## Limits

This is **not** an accuracy or calibration improvement. Re-scoring real
research run outcomes can increase the count of internally admissible
research scores if underlying 90-minute source evidence exists. It does
not prove the independent authenticity of ESPN, its clock, the historical
xG availability, or a truly untouched held-out sample. The official M100
release gate remains **CLOSED**, and research directions remain `NO_CALL`.
