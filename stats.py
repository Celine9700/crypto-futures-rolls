"""Block bootstrap, HAC errors, Holm correction, power and out-of-sample fit."""
import math

import numpy as np
from scipy.stats import norm


def block_indices(n, block, reps, seed):
    """Circular block bootstrap row numbers, reps by n."""
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n, size=(reps, math.ceil(n / block)))
    return ((starts[:, :, None] + np.arange(block)) % n).reshape(reps, -1)[:, :n]


def mean_test(x, block=20, reps=10_000, seed=7, scale=365.0):
    """Mean of a daily series, scaled to a year, with a 95% interval and a two-sided p-value."""
    x = np.asarray(x, float)
    parts = [x[block_indices(len(x), block, min(1000, reps - k), seed + k)].mean(1) for k in range(0, reps, 1000)]
    boot = np.concatenate(parts)
    mean = x.mean()
    p = (1 + np.sum(np.abs(boot - mean) >= abs(mean))) / (reps + 1)
    low, high = np.quantile(boot, [0.025, 0.975])
    return {"mean": mean * scale, "low": low * scale, "high": high * scale, "se": boot.std(ddof=1) * scale, "p": float(p), "n": len(x)}


def holm(p):
    """Holm step-down adjusted p-values, in the original order."""
    p = np.asarray(p, float)
    order = np.argsort(p)
    adjusted, running = np.empty(len(p)), 0.0
    for rank, i in enumerate(order):
        running = max(running, (len(p) - rank) * p[i])
        adjusted[i] = min(1.0, running)
    return adjusted.tolist()


def hac(x, y, lags):
    """OLS of y on a constant and x with Newey-West (Bartlett) errors. Returns slope, error, t and p."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    X = np.column_stack([np.ones(len(x)), x])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    u = X * (y - X @ beta)[:, None]
    S = u.T @ u
    for k in range(1, lags + 1):
        g = u[k:].T @ u[:-k]
        S += (1 - k / (lags + 1)) * (g + g.T)
    inv = np.linalg.inv(X.T @ X)
    se = math.sqrt((inv @ S @ inv)[1, 1])
    t = beta[1] / se
    return {"slope": float(beta[1]), "se": se, "t": float(t), "p": float(2 * norm.sf(abs(t))), "n": len(x)}


def slope_bootstrap(x, y, block, reps=5000, seed=11):
    """Two-sided p-value for the slope from resampling blocks of (x, y) pairs."""
    x, y = np.asarray(x, float), np.asarray(y, float)

    def slope(a, b):
        a = a - a.mean(-1, keepdims=True)
        return (a * (b - b.mean(-1, keepdims=True))).sum(-1) / (a * a).sum(-1)
    base = slope(x, y)
    boot = []
    for k in range(0, reps, 500):
        i = block_indices(len(x), block, min(500, reps - k), seed + k)
        boot.append(slope(x[i], y[i]))
    boot = np.concatenate(boot)
    low, high = np.quantile(boot, [0.025, 0.975])
    return {"p": float((1 + np.sum(np.abs(boot - base) >= abs(base))) / (len(boot) + 1)), "low": float(low), "high": float(high)}


def out_of_sample(x, y, horizon, first, step=30, start=None):
    """Forecast y with an expanding regression on x. y[i] is only known at i + horizon.

    first: rows needed before the first forecast. start: first row to score.
    Returns R2 against zero and against the mean known at the time.
    """
    x, y = np.asarray(x, float), np.asarray(y, float)
    forecast, average = np.full(len(y), np.nan), np.full(len(y), np.nan)
    beta = None
    for i in range(first + horizon, len(y)):
        if beta is None or (i - first - horizon) % step == 0:
            known = i - horizon      # the return ending today finishes after the decision
            beta = np.linalg.lstsq(np.column_stack([np.ones(known), x[:known]]), y[:known], rcond=None)[0]
            mean = y[:known].mean()
        forecast[i], average[i] = beta[0] + beta[1] * x[i], mean
    ok = ~np.isnan(forecast)
    if start is not None:
        ok &= np.arange(len(y)) >= start
    if not ok.any():
        return {"n": 0, "r2_vs_zero": None, "r2_vs_mean": None}
    error = np.sum((y[ok] - forecast[ok]) ** 2)
    return {"n": int(ok.sum()), "r2_vs_zero": float(1 - error / np.sum(y[ok] ** 2)),
            "r2_vs_mean": float(1 - error / np.sum((y[ok] - average[ok]) ** 2))}


def detectable(se_per_root_day, days, power=0.8, alpha=0.05):
    """Smallest yearly mean that a two-sided test finds with the given power."""
    return (norm.ppf(1 - alpha / 2) + norm.ppf(power)) * se_per_root_day / math.sqrt(days) * 365
