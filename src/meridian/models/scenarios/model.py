"""Low-dimensional distributed lags with paired quarter-block simulation."""

import numpy as np
from statsmodels.tsa.stattools import acf

from meridian.ingest.contracts import check, shift_month

from .contracts import Estimate, Limit, Range, Unavailable
from .data import NAMES, close


def design(panel, lag):
    check(lag in (1, 2))
    a = panel.levels
    x = np.column_stack([a[lag - 1 : -1, 0], a[:-lag, 1:]])
    return x, a[lag:, 0]


def solve(x, y, penalty):
    """Fit one or a batch of ridge regressions in standardized space. Return natural units."""
    mean = x.mean(axis=-2, keepdims=True)
    sd = x.std(axis=-2, keepdims=True)
    if np.any(sd < 1.0e-9):
        raise Unavailable("Constant or nearly constant regressor")
    z = (x - mean) / sd
    transpose = np.swapaxes(z, -1, -2)
    gram = transpose @ z + penalty * x.shape[-2] * np.eye(x.shape[-1])
    slopes = np.linalg.solve(gram, transpose @ y[..., None])[..., 0] / sd[..., 0, :]
    base = y.mean(axis=-1) - (mean[..., 0, :] * slopes).sum(axis=-1)
    return np.concatenate((base[..., None], slopes), axis=-1)


def fit(panel, cfg, lag=1, penalty=None):
    x, y = design(panel, lag)
    if len(y) < 80 or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise Unavailable("Insufficient or invalid training panel")
    std = x.std(axis=0)
    if min(std) < 1.0e-9 or np.linalg.matrix_rank(x - x.mean(0)) != 3:
        raise Unavailable("Rank deficient exposure history")
    vif = np.diag(np.linalg.inv(np.corrcoef(x.T)))
    if max(vif) > cfg["max_vif"]:
        raise Unavailable("Excessive collinearity")
    lam = cfg["penalty"] if penalty is None else penalty
    check(0 <= lam <= 1)
    b = solve(x, y, lam)
    if not np.isfinite(b).all() or abs(b[1]) >= 1:
        raise Unavailable("Invalid or nonstationary fitted GDP recursion")
    residual = y - b[0] - x @ b[1:]
    if residual.std() < 1e-9:
        raise Unavailable("Residual uncertainty not estimable")
    return Estimate(
        exposure_lag=lag,
        first_target=panel.quarters[lag],
        last_target=panel.quarters[-1],
        n=len(y),
        intercept=b[0],
        gdp=b[1],
        payroll=b[2],
        funds=b[3],
        penalty=lam,
        vif=dict(zip(NAMES, vif, strict=True)),
        residual_acf1=acf(residual, nlags=1, fft=False)[1],
        residual_sd=residual.std(ddof=1),
    )


def limits(panel, cfg):
    rules = cfg["guardrails"]
    result = {}
    for j, key in enumerate(("payroll", "funds"), 1):
        values = panel.levels[:, j]
        steps = np.diff(values)
        lo, hi = np.quantile(steps, rules["change_quantiles"])
        cap = rules["max_abs_pp"][key]
        a, b = np.quantile(values, rules["typical_quantiles"])
        anchor = panel.anchor[j - 1]
        result[key] = Limit(
            low_pp=max(lo, -cap, values.min() - anchor),
            high_pp=min(hi, cap, values.max() - anchor),
            observed_min=min(values),
            observed_max=max(values),
            typical_low=a,
            typical_high=b,
            step_min=min(steps),
            step_max=max(steps),
        )
    return result


def paths(panel, spec, cfg):
    check(
        spec.economy == "USA" and spec.horizon <= cfg["max_horizon"], "unsupported country or horizon"
    )
    dates = [close(shift_month(panel.current, 3 * j)) for j in range(spec.horizon)]
    check(
        spec.implementation in dates and spec.implementation > panel.cutoff,
        "implementation must be an unobserved quarter close in the requested path",
    )
    first = dates.index(spec.implementation)
    base = np.tile(np.asarray(panel.anchor, dtype=float), (spec.horizon, 1))
    altered = base.copy()
    j = ("payroll", "funds").index(spec.variable)
    changes = np.zeros(spec.horizon)
    if spec.kind == "path":
        check(len(spec.pp) == spec.horizon - first, "provide all remaining deviations from baseline")
        changes[first:] = spec.pp
    elif spec.kind == "sustained":
        changes[first:] = spec.pp[0]
    else:
        changes[first] = spec.pp[0]
    bounds = limits(panel, cfg)[spec.variable]
    check(
        np.all((changes >= bounds.low_pp) & (changes <= bounds.high_pp)),
        f"{spec.variable} outside supported range [{bounds.low_pp:.5f}, {bounds.high_pp:.5f}] pp",
    )
    jumps = np.diff(np.r_[0.0, changes])
    check(
        min(jumps) >= bounds.step_min and max(jumps) <= bounds.step_max,
        "path reversal outside historical step range",
    )
    altered[:, j] += changes
    # Check the jump from the preceding observed close as well as the change vs baseline.
    steps = np.diff(np.r_[panel.levels[-1, j + 1], altered[:, j]])
    check(
        min(steps) >= bounds.step_min and max(steps) <= bounds.step_max,
        "unsupported close-to-close move",
    )
    notes = []
    if min(altered[:, j]) < bounds.typical_low or max(altered[:, j]) > bounds.typical_high:
        notes.append("Extrapolation warning: level outside the central 90% of observed closes.")
    if np.any(changes) and first == 0:
        notes.append(
            "First implementation month is in progress. Its final monthly value is hypothetical."
        )
    if max(abs(jumps)) > max(abs(bounds.low_pp), abs(bounds.high_pp)):
        notes.append("Large path reversal relative to the single-step shock limits.")
    return base, altered, notes


def simulate(panel, coefs, path, lag=1, innovations=None):
    """Column zero is the shared current-quarter bridge. Never read GDP at or after that quarter."""
    b = np.atleast_2d(coefs)
    n = len(path) + 1
    check(1 <= len(path) <= 4 and path.shape == (len(path), 2) and lag in (1, 2))
    check(b.shape[1] == 4 and np.isfinite(b).all() and np.isfinite(path).all())
    errors = np.zeros((len(b), n)) if innovations is None else innovations
    check(errors.shape == (len(b), n))
    x = np.vstack((panel.levels[-lag:, 1:], path))[:n]
    out = np.empty_like(errors, dtype=float)
    previous = panel.levels[-1, 0]
    for i, (payroll, funds) in enumerate(x):
        previous = b[:, 0] + b[:, 1] * previous + b[:, 2] * payroll + b[:, 3] * funds + errors[:, i]
        out[:, i] = previous
    check(np.isfinite(out).all(), "non-finite simulation")
    return out


def blocks(rng, n, draws, length, size):
    check(1 <= length <= n and 1 <= size <= n)
    starts = rng.integers(0, n - length + 1, size=(draws, (size + length - 1) // length))
    return (starts[..., None] + np.arange(length)).reshape(draws, -1)[:, :size]


def bootstrap(panel, estimate, settings, horizon):
    draws, length, seed = (settings[k] for k in ("draws", "block", "seed"))
    check(200 <= draws <= 5000 and 1 <= length <= 12 and 1 <= horizon <= 4, "unsafe simulation budget")
    x, y = design(panel, estimate.exposure_lag)
    check(estimate.n == len(y) and estimate.last_target == panel.quarters[-1])
    rng = np.random.default_rng(seed)
    ix = blocks(rng, len(y), draws, length, len(y))
    coefs = solve(x[ix], y[ix], estimate.penalty)
    errors = y - estimate.intercept - x @ np.array(estimate.coefficients[1:])
    errors -= errors.mean()
    noise = errors[blocks(rng, len(y), draws, length, horizon + 1)]
    return coefs, noise


def ranges(point, samples):
    qs = np.quantile(samples, [0.025, 0.10, 0.90, 0.975], axis=0)
    return tuple(
        Range(point=v, lower95=a, lower80=b, upper80=c, upper95=d)
        for v, (a, b, c, d) in zip(point, qs.T, strict=True)
    )


def trajectories(panel, model, base, alternative, settings):
    b, noise = bootstrap(panel, model, settings, len(base))
    lag = model.exposure_lag
    center = simulate(panel, model.coefficients, base, lag)[0]
    scenario = simulate(panel, model.coefficients, alternative, lag)[0]
    draws = simulate(panel, b, base, lag, noise)
    changed = simulate(panel, b, alternative, lag, noise)
    return (
        ranges(center, draws),
        ranges(scenario, changed),
        ranges(scenario - center, changed - draws),
        float(np.mean(abs(b[:, 1]) >= 1)),
    )
