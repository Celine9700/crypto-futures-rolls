"""Does the shape of the curve predict what happens next?"""
import math

import numpy as np

import stats

PREDICTORS = ("level", "slope", "change")
TARGETS = ("spot", "hedged", "spread")


def features(days):
    """Level, slope and weekly change of the annualised basis, from bars known by 07:00."""
    level, slope = [], []
    for d in days:
        rows = [r for r in d["contracts"] if not r["is_expiry"] and r["info_basis"] is not None and r["days_to_expiry"] >= 7]
        y = [(r["days_to_expiry"], r["info_basis"] / r["days_to_expiry"] * 365) for r in rows]
        if not y:
            level.append(math.nan)
            slope.append(math.nan)
            continue
        # Level: the yield interpolated to 90 days, or the closest contract when 90 is outside the curve.
        level.append(float(np.interp(90, [a for a, _ in y], [b for _, b in y])))
        slope.append(y[1][1] - y[0][1] if len(y) > 1 else math.nan)
    level = np.array(level)
    change = np.full(len(level), math.nan)
    change[7:] = level[7:] - level[:-7]
    return {"level": level, "slope": np.array(slope), "change": change}


def outcomes(days, h):
    """Log returns from 08:00 today to 08:00 in h days, on the same contracts throughout."""
    n = len(days)
    out = {k: np.full(n, math.nan) for k in TARGETS}
    tables = [{r["series"]: r["price"] for r in d["contracts"]} for d in days]
    for i in range(n - h):
        now, then = days[i], days[i + h]
        spot = math.log(then["spot"] / now["spot"])
        out["spot"][i] = spot
        rows = [r for r in now["contracts"] if not r["is_expiry"] and r["days_to_expiry"] > h and r["price"] and tables[i + h].get(r["series"])]
        moves = [math.log(tables[i + h][r["series"]] / r["price"]) for r in rows]
        if moves:
            out["hedged"][i] = spot - moves[0]
        if len(moves) > 1:
            out["spread"][i] = moves[1] - moves[0]
    return out


def study(days, coin, horizons=(7, 30), first_fit=365, score_from=None, reps=5000):
    """In-sample slopes and out-of-sample fit for every predictor, target and horizon.

    score_from: first day to include. Earlier days are used only to fit forecasts.
    """
    x = features(days)
    start = 0 if score_from is None else next(i for i, d in enumerate(days) if d["day"].date() >= score_from)
    rows = []
    for h in horizons:
        y = outcomes(days, h)
        for t in TARGETS:
            for p in PREDICTORS:
                keep = np.flatnonzero(~np.isnan(x[p]) & ~np.isnan(y[t]))
                a, b, position = x[p][keep] * 100, y[t][keep] * 1e4, int(np.searchsorted(keep, start))
                fit = stats.hac(a[position:], b[position:], 2 * h)
                boot = stats.slope_bootstrap(a[position:], b[position:], max(20, 2 * h), reps)
                oos = stats.out_of_sample(a, b, h, first_fit, start=position)
                rows.append({"coin": coin, "target": t, "predictor": p, "horizon": h, "slope_bps_per_point": fit["slope"], "hac_t": fit["t"],
                             "hac_p": fit["p"], "boot_p": boot["p"], "low": boot["low"], "high": boot["high"], "n": fit["n"],
                             "oos_n": oos["n"], "r2_vs_zero": oos["r2_vs_zero"], "r2_vs_mean": oos["r2_vs_mean"]})
    return rows


def adjust(rows):
    """Holm across the whole grid, on the larger of the two p-values."""
    for r, p in zip(rows, stats.holm([max(r["hac_p"], r["boot_p"]) for r in rows])):
        r["holm_p"] = p
    return rows
