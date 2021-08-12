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
