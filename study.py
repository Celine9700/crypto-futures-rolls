"""Turn the warehouse into daily accounts for every rule and compare them."""
import csv
import datetime as dt
import json
from collections import defaultdict

import numpy as np

import engine
import rules
import stats
from warehouse import ROOT, frame

PROTOCOL = json.loads((ROOT / "protocol.json").read_text()) if (ROOT / "protocol.json").exists() else {}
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


def as_perpetual(days):
    """The same days with the perpetual as the only contract."""
    out = []
    for d in days:
        row = {"series": "perp", "days_to_expiry": None, "info_basis": 0.0, "info_volume": 0.0, "is_expiry": False,
               "price": d["perp"], "can_trade": d["perp_can_trade"], "multiplier": 100 if d["coin"] == "BTC" else 10}
        out.append({**d, "contracts": [row] if d["perp"] else []})
    return out


def make_costs(name="base"):
    c = PROTOCOL["costs"]
    s = {**c, **c["scenarios"][name]}
    spreads = json.loads((ROOT / "reports" / "spreads.json").read_text())["summary"]
    table = {k: v["mean_bps"] for k, v in spreads.items()} | c["assumed_half_spread_bps"]
    return engine.Costs(s["futures_fee"], s["spot_fee"], s["delivery_fee"], table, c["spot_half_spread_bps"], s.get("spread_multiple", 1.0))


def rule_named(name, venue, coin, costs, choice):
    if name == "fixed":
        return rules.fixed(choice["roll_days"])
    if name == "settle":
        return rules.to_settlement
    if name == "volume":
        return rules.volume_crossover
    if name == "perp":
        return rules.always("perp")
    if name == "carry":
        def cost_of(row):
            return costs.futures_fee + costs.half(venue, coin, engine.kind_of(row))
        c = PROTOCOL["carry_rule"]
        return rules.carry(cost_of, choice["horizon"], choice["multiple"], c["min_days"], c["min_volume_usd"][venue])
    raise ValueError(name)


def info_only(rule):
    """Pass a rule nothing except the columns known at 07:00."""
    return lambda held, rows, day: rule(held, [{k: r[k] for k in INFO} for r in rows], day)


def run(data, venue, name, costs, choice, first=None, last=None, coins=None):
    """Run one rule on every coin of a venue. Returns {coin: (book, trades)}."""
    margin = engine.Margin(**PROTOCOL["margin"])
    out = {}
    for (v, coin), days in sorted(data.items()):
        days = live(days, first, last)
        if v != venue or (coins and coin not in coins) or len(days) < 30:
            continue
        if name == "perp":
            days = as_perpetual(days)
        out[coin] = engine.simulate(days, info_only(rule_named(name, v, coin, costs, choice)), costs, margin)
    return out


def average(result):
    """Equal-weight daily return across the coins with an open account that day."""
    by_day = defaultdict(list)
    for book, _ in result.values():
        for b in book:
            by_day[b["day"]].append(b["ret"])
    return {d: float(np.mean(v)) for d, v in sorted(by_day.items())}


def summarise(result, linear):
    daily = np.array(list(average(result).values()))
    parts = {p: float(np.mean([sum(b[p] for b in book) / (len(book) / 365) / book[0]["start_value"] * 100 for book, _ in result.values()]))
             for p in engine.PARTS}
    ratios = [b["margin_ratio"] for book, _ in result.values() for b in book if b["margin_ratio"] is not None]
    actions = [t["action"] for _, ts in result.values() for t in ts]
    wealth = np.cumprod(1 + daily)
    return {"days": len(daily), "coins": len(result), "mean_pct_per_year": float(daily.mean() * 36500),
            "vol_pct_per_year": float(daily.std(ddof=1) * np.sqrt(365) * 100),
            "max_drawdown_pct": float((1 - wealth / np.maximum.accumulate(np.maximum(wealth, 1))).max() * 100),
            "parts_pct_of_start_per_year": parts, "worst_margin_ratio": float(min(ratios)) if ratios else None,
            "days_under_2pct_margin": sum(r < 0.02 for r in ratios) if linear else None,
            "highest_margin_ratio": float(max(ratios)) if ratios else None,
            "trades": {a: actions.count(a) for a in sorted(set(actions))},
            "idle_days": int(sum(b["held"] is None for book, _ in result.values() for b in book))}


def compare(a, b, block=20, reps=10_000):
    """Paired daily difference a - b, in percent a year."""
    ra, rb = average(a), average(b)
    keys = sorted(ra.keys() & rb.keys())
    if len(keys) != len(ra) or len(keys) != len(rb):
        raise ValueError("the two strategies cover different days")
    t = stats.mean_test([(ra[k] - rb[k]) * 100 for k in keys], block, reps)
    return t


def bill_returns(days):
    """Daily return on three-month bills, using the last rate published at least two days earlier."""
    with open(ROOT / "data" / "api" / "DTB3.csv") as f:
        rows = [(dt.date.fromisoformat(r[0]), float(r[1])) for r in list(csv.reader(f))[1:] if r[1] not in ("", ".")]
    out, i = {}, 0
    for d in days:
        while i + 1 < len(rows) and rows[i + 1][0] <= d.date() - dt.timedelta(days=2):
            i += 1
        out[d] = rows[i][1] / 100 / 365
    return out


def ledger(book, trades, day):
    """The roll-day entries for one account, ready to check by hand."""
    b = next(x for x in book if x["day"] == day)
    before = book[book.index(b) - 1]
    return {"day": str(day), "held_before": before["held"], "held_after": b["held"], "value_before": before["value"],
            "value_after": b["value"], **{p: b[p] for p in engine.PARTS},
            "trades": [{**t, "day": str(t["day"])} for t in trades if t["day"] == day]}


def decompose(data, venue, coin, costs, choice, first, last):
    """Split each hedge's basis income into time passing and the yield changing.

    b = y * T, so b0 - b1 = y0 * (T0 - T1) + T1 * (y0 - y1), exactly.
    """
    days = live(data[venue, coin], first, last)
    book, _ = run(data, venue, "fixed", costs, choice, first, last, [coin])[coin]
    rows = []
    prev = None
    for d, b in zip(days, book):
        table = {r["series"]: r for r in d["contracts"]}
        if prev and prev["held"]:
            now, old = table[prev["held"]], prev["table"][prev["held"]]
            b0, b1 = np.log(old["price"] / prev["spot"]), np.log(now["price"] / d["spot"])
            t0, t1 = old["days_to_expiry"] / 365, now["days_to_expiry"] / 365
            y0, y1 = b0 / t0, (b1 / t1 if t1 > 0 else 0.0)
            roll = y0 * (t0 - t1)
            shift = t1 * (y0 - y1) if t1 > 0 else b0 - b1 - roll
            funding = d["funding_rate"]
            rows.append({"day": d["day"], "series": prev["held"], "basis_income": b0 - b1, "time": roll, "yield_change": shift, "funding": funding})
        prev = {"held": b["held"], "table": table, "spot": d["spot"]}
    return rows


def by_contract(rows):
    """Dated basis income against perpetual funding over identical days."""
    out = {}
    for r in rows:
        e = out.setdefault(r["series"], {"first": str(r["day"].date()), "days": 0, "basis_income": 0.0, "time": 0.0, "yield_change": 0.0, "funding": 0.0})
        for k in ("basis_income", "time", "yield_change", "funding"):
            e[k] += r[k] * 100
        e["days"] += 1
        e["last"] = str(r["day"].date())
    return out
