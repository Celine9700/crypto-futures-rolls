import numpy as np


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
