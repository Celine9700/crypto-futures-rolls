"""Do two neighbouring contracts move together, and can the gap be traded?"""
import math

import numpy as np
from statsmodels.tsa.stattools import coint

import stats
from warehouse import frame


def overlap(con, venue, coin):
    """Hourly log closes for each neighbouring pair of contracts while both traded."""
    names = frame(con, f"SELECT series, expiry FROM contracts WHERE venue='{venue}' AND coin='{coin}' ORDER BY expiry")["series"].to_list()
    for near, far in zip(names, names[1:]):
        t = frame(con, f"""SELECT a.event_time, ln(a.close) AS near, ln(b.close) AS far FROM bars a JOIN bars b USING (event_time)
                           JOIN contracts c ON c.series = a.series
                           WHERE a.series='{near}' AND b.series='{far}' AND a.volume > 0 AND b.volume > 0
                             AND a.event_time < c.expiry - INTERVAL 1 DAY ORDER BY 1""")
        if len(t) >= 1000:
            yield near, far, t["event_time"].to_list(), t["near"].to_numpy(), t["far"].to_numpy()


def trade_gap(near, far, cost, window=720, enter=2.0, leave=0.5):
    """Trade the residual with a hedge ratio fitted only on the previous `window` hours.

    A signal at one close is filled at the next close. Returns one dict per trade,
    in log-return units of the far leg. cost is the one-way cost per leg.
    """
    trades, side, entry = [], 0, None
    wanted, frozen = 0, None
    for i in range(window, len(near)):
        if wanted != side:
            if side:
                gross = side * ((far[i] - far[entry]) - frozen[1] * (near[i] - near[entry]))
                trades.append({"gross": gross, "net": gross - 2 * cost * (1 + abs(frozen[1])), "hours": i - entry, "beta": frozen[1]})
            side, entry = wanted, i
        if i == len(near) - 1:
            break
        if side == 0:
            a, b = near[i - window:i], far[i - window:i]
            beta = float(np.cov(a, b)[0, 1] / a.var(ddof=1))
            alpha = b.mean() - beta * a.mean()
            sd = (b - alpha - beta * a).std(ddof=2)
            frozen = (alpha, beta, sd)
        z = (far[i] - frozen[0] - frozen[1] * near[i]) / frozen[2]
        if side == 0:
            wanted = -1 if z > enter else 1 if z < -enter else 0
        elif side * z > -leave or i == len(near) - 2:
            wanted = 0
    return trades


def study(con, venue, coins, cost, first=None, last=None):
    rows, trades = [], []
    for coin in coins:
        for near, far, times, a, b in overlap(con, venue, coin):
            use = [i for i, t in enumerate(times) if (first is None or t >= first) and (last is None or t <= last)]
            if len(use) < 1000:
                continue
            a, b = a[use], b[use]
            stat, p, _ = coint(b, a, trend="c", autolag="aic", maxlag=24)
            done = trade_gap(a, b, cost)
            trades += [{**t, "pair": f"{near}/{far}"} for t in done]
            rows.append({"near": near, "far": far, "hours": len(a), "beta": float(np.polyfit(a, b, 1)[0]), "stat": float(stat), "p": float(p),
                         "trades": len(done), "gross_bps": float(sum(t["gross"] for t in done) * 1e4), "net_bps": float(sum(t["net"] for t in done) * 1e4)})
    for r, p in zip(rows, stats.holm([r["p"] for r in rows])):
        r["holm_p"] = p
    out = {"pairs": rows, "rejected_after_holm": sum(r["holm_p"] < 0.05 for r in rows), "trades": len(trades)}
    if len(trades) > 1:
        net = np.array([t["net"] for t in trades]) * 1e4
        gross = np.array([t["gross"] for t in trades]) * 1e4
        out |= {"mean_gross_bps": float(gross.mean()), "mean_net_bps": float(net.mean()),
                "net_se_bps": float(net.std(ddof=1) / math.sqrt(len(net))), "median_hours": float(np.median([t["hours"] for t in trades]))}
    return out
