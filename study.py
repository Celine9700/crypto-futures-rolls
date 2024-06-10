"""Turn the warehouse into daily accounts for every rule and compare them."""
from collections import defaultdict

import numpy as np

import engine
import rules
import stats
from warehouse import frame

PROTOCOL = {"margin": {}, "carry_rule": {"min_days": 7, "min_volume_usd": {"um": 0, "cm": 0}}}
INFO = ("series", "days_to_expiry", "info_basis", "info_volume")


def load_days(con):
    """{(venue, coin): [one dict per day]} from the point-in-time panel."""
    contracts = defaultdict(list)
    for r in frame(con, "SELECT * FROM panel").iter_rows(named=True):
        contracts[r["venue"], r["coin"], r["day"]].append(r)
    out = defaultdict(list)
    for r in frame(con, "SELECT * FROM reference WHERE spot IS NOT NULL").iter_rows(named=True):
        r["contracts"] = contracts.get((r["venue"], r["coin"], r["day"]), [])
        out[r["venue"], r["coin"]].append(r)
    return out


def live(days, first=None, last=None):
    """Days from the first visible contract to the last one, inside the window."""
    on = [i for i, d in enumerate(days) if d["contracts"]]
    if not on:
        return []
    return [d for d in days[on[0]:on[-1] + 1] if (first is None or d["day"].date() >= first) and (last is None or d["day"].date() <= last)]


def info_only(rule):
    """Pass a rule nothing except the columns known at 07:00."""
    return lambda held, rows, day: rule(held, [{k: r[k] for k in INFO} for r in rows], day)
