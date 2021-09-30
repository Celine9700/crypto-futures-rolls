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
