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
