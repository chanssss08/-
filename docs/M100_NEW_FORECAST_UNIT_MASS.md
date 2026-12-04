# M99 / M100 next-forecast 1X2 unit-mass invariant

## Real defect and scope

The M99 diagnostic entrypoint previously normalized H/D/A raw research
probabilities and then **rounded each class independently to four decimal
places**. For example, legal xG-only inputs can yield 0.9999 instead of
1.0000. These vectors are unsuitable for strict future scoring and can
trigger false invalid-probability errors.

The new diagnostic serializer reuses the existing deterministic
largest-remainder six-decimal unit-mass formatter already used for
structural Poisson 1X2 distributions. It applies **after** the same
historical model/market blend and normalization. No feature weights,
xG model assumptions, bookmaker line rules, or outcome labels change.
The existing M99 public diagnostic direction/margin remains research-only.

The M100 forward research freeze additionally checks **before writing any
original frozen evidence** that:

- The result is an eligible research forecast with production disabled.
- Exactly three finite H/D/A probabilities exist in [0,1].
- The research forecast's H/D/A vector agrees with its original structural
  model probability vector.
- The decimal-serialized three-class mass equals **exactly 1.000000**.

A future malformed forecast is rejected **before** creating a new freeze,
rather than introducing a future invalid research case for postmatch.

## Historical immutability

Previous original 2026-10-23 frozen forecasts remain unchanged. The
two verified original vectors that sum to 0.999999 because of six-decimal
rounding remain scoreable under the existing bounded historic decimal
tolerance. This is intentional; replay, scores, Brier/log-loss and original
SHA fingerprints are **never changed** by a new serialization safeguard.

The fix is an engineering consistency correction, **not** empirical model
training, a calibration improvement, an out-of-sample accuracy result, or
a production-ready release.

## Verification plan

The new unit tests exercise xG-only, market-only and blended research
diagnostics, 35 xG parameter pairings, original blend caps and unchanged
direction, exact future unit mass, malformed/forged future freezes and
immutable historically recorded shortfall vectors.

The normal three GitHub Actions checks remain required for formal CI.
If GitHub Actions fails to allocate a runner, report that separately;
passing a local synthetic check is not equivalent to a complete CI run.
