"""Rules that choose which contract to be short.

Each rule is called once a day with the contract held now and the visible
contracts, nearest expiry first. It returns a series name, or None when nothing fits.
"""


def after(rows, held):
    """Contracts expiring later than the one held. rows are sorted by expiry."""
    names = [r["series"] for r in rows]
    return rows[names.index(held) + 1:] if held in names else rows


def fixed(roll_days):
    """Hold the nearest contract and move on roll_days before it expires."""
    def rule(held, rows, day):
        good = [r["series"] for r in rows if r["days_to_expiry"] > roll_days]
        if held is None:
            return good[0] if good else None
        if held in good:
            return held
        later = [r["series"] for r in after(rows, held) if r["days_to_expiry"] > roll_days]
        return later[0] if later else held
    return rule


def to_settlement(held, rows, day):
    """Hold the nearest contract until the exchange settles it."""
    return held if held else (rows[0]["series"] if rows else None)


def volume_crossover(held, rows, day):
    """Move on once a later contract traded more over the last 24 known hours. Never move back."""
    if not rows:
        return None
    if held is None:
        return max(rows, key=lambda r: r["info_volume"])["series"]
    now = next(r for r in rows if r["series"] == held)
    later = [r for r in after(rows, held) if r["info_volume"] > now["info_volume"]]
    return max(later, key=lambda r: r["info_volume"])["series"] if later else held


def annual(row):
    return row["info_basis"] / row["days_to_expiry"] * 365


def carry(cost_of, horizon, multiple, min_days, min_volume):
    """Hold the contract with the best annualised basis after paying to move.

    Move only if the extra yield, earned over `horizon` days or until either
    contract expires, beats `multiple` times the cost of the two trades.
    """
    def rule(held, rows, day):
        good = [r for r in rows if r["days_to_expiry"] >= min_days and r["info_volume"] >= min_volume]
        if held is None:
            if not good:
                return rows[-1]["series"] if rows else None
            # Entry cost is spread over the life of the contract.
            return max(good, key=lambda r: annual(r) - cost_of(r) / r["days_to_expiry"] * 365)["series"]
        now = next(r for r in rows if r["series"] == held)
        if now["info_basis"] is None:
            return held
        best, gain = held, 0.0
        for r in good:
            if r["series"] == held:
                continue
            span = min(horizon, now["days_to_expiry"], r["days_to_expiry"])
            extra = (annual(r) - annual(now)) * span / 365 - multiple * (cost_of(now) + cost_of(r))
            if extra > gain:
                best, gain = r["series"], extra
        return best
    return rule


def always(series):
    """Hold one contract for ever, used for the perpetual."""
    return lambda held, rows, day: series
