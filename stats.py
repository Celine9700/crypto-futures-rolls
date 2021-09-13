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
