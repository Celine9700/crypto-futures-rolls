"""Rebuild every USDT- and coin-margined account from its list of trades and the raw files.

This does not use the warehouse, the SQL or the daily books. Prices are read
again straight from the archive, and settlement can also use the price the
exchange published. Writes reports/verify.json.
"""
import datetime as dt
import json

import numpy as np

import run
import study
from engine import kind_of
from warehouse import RAW, ROOT, build, read_zip

CACHE = {}


def bar(folder, name, day):
    """Close of the hourly bar from 07:00 to 08:00, read from the monthly or daily zip."""
    month = folder / f"{name}-1h-{day:%Y-%m}.zip"
    daily = folder.parent.parent.parent.parent / "daily" / folder.parent.parent.name / folder.parent.name / "1h" / f"{name}-1h-{day:%Y-%m-%d}.zip"
    stamp = int((day - dt.timedelta(hours=1)).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
    for path in (month, daily):
        if path.exists():
            if path not in CACHE:
                t = read_zip(path)
                CACHE[path] = {(int(a) // 1000 if int(a) > 10**14 else int(a)): float(c) for a, c in zip(t[t.columns[0]], t[t.columns[4]])}
            if stamp in CACHE[path]:
                return CACHE[path][stamp]
    raise KeyError((name, day))


def published(series, day):
    pair = series.split(":")[1].rsplit("_", 1)[0]
    for x in json.loads((ROOT / "data" / "api" / f"delivery_{pair}.json").read_text()):
        if dt.datetime.fromtimestamp(x["deliveryTime"] / 1000, dt.timezone.utc).date() == day.date():
            return x["deliveryPrice"]
    return None


def rebuild(venue, coin, trades, costs, official):
    """Final dollars from the trades alone: cash from coins, futures profit leg by leg, and costs."""
    cash, coins, short, entry = 1_000_000.0, 0.0, 0.0, None
    inverse = venue == "cm"
    for t in trades:
        day = t["day"]
        spot_folder = (RAW / "futures/cm/monthly/indexPriceKlines" / f"{coin}USD" / "1h", f"{coin}USD") if inverse else (RAW / "spot/monthly/klines" / f"{coin}USDT" / "1h", f"{coin}USDT")
        spot = bar(*spot_folder, day)
        if t["series"] == "spot":
            sign = 1 if t["action"] == "buy" else -1
            quantity = t["size"]
            cash -= sign * quantity * spot + quantity * spot * (costs.spot_fee + costs.spot_half(coin))
            coins += sign * quantity
            continue
        if t["action"] == "settle":
            price = (published(t["series"], day) if official else None) or t["price"]
            rate = costs.delivery_fee
        else:
            name = t["series"].split(":")[1]
            price = bar(RAW / "futures" / venue / "monthly" / "klines" / name / "1h", name, day)
            left = (dt.datetime.strptime(t["series"][-6:], "%y%m%d") - day.replace(hour=0)).days
            rate = costs.futures_fee + costs.half(venue, coin, kind_of({"days_to_expiry": left}))
        if entry is not None:
            gain = short * (1 / price - 1 / entry) if inverse else short * (entry - price)
            coins, cash = (coins + gain, cash) if inverse else (coins, cash + gain)
        traded = t["size"] / price * spot if inverse else t["size"] * price
        if inverse and coins > 0:
            coins -= traded * rate / spot
        else:
            cash -= traded * rate
        short = t["short_after"]
        entry = price if short else None
    return cash + coins * spot


def main():
    d = run.P["dates"]
    first, last = run.DAY(d["test_first"]), run.DAY(d["test_last"])
    con = build(ROOT / "data" / f"stage_{last + dt.timedelta(days=1)}", d["development_first"], str(last))
    data, costs, out = study.load_days(con), study.make_costs(), {}
    saved = json.loads((ROOT / "reports" / "test_daily.json").read_text())
    for venue in ("um", "cm"):
        for name in ("fixed", "settle", "volume", "carry"):
            result = study.run(data, venue, name, costs, run.P["choice"], first, last)
            daily = study.average(result)
            repeat = max(abs(daily[k] - v) for k, v in zip(daily, saved[f"{venue}:{name}"].values()))
            gaps, moved = [], []
            for coin, (book, trades) in result.items():
                end = book[-1]["value"]
                gaps.append(abs(rebuild(venue, coin, trades, costs, False) - end))
                moved.append((rebuild(venue, coin, trades, costs, True) - end) / 1e4 / (len(book) / 365))
            held = [r["days_to_expiry"] for (v, coin), days in data.items() if v == venue and coin in result
                    for b, x in zip(result[coin][0], study.live(days, first, last)) for r in x["contracts"] if r["series"] == b["held"]]
            out[f"{venue}:{name}"] = {"accounts": len(gaps), "largest_gap_usd": max(gaps), "largest_daily_difference_from_saved_run": repeat,
                                      "effect_of_published_settlement_pct_per_year": float(np.mean(moved)),
                                      "share_of_days_in_later_contract": float(np.mean([h > 95 for h in held])), "mean_days_to_expiry": float(np.mean(held))}
    q = con.execute("SELECT series, n FROM quality WHERE check_name='stale_price' AND n > 0").fetchall()
    out["stale_series"] = [list(x) for x in q]
    out["median_daily_volume_usd"] = {f"{v}:{c}": x for v, c, x in con.execute(
        f"SELECT venue, coin, median(info_volume) FROM panel WHERE NOT is_expiry AND day >= TIMESTAMP '{first}' GROUP BY ALL ORDER BY ALL").fetchall()}
    fixed = study.run(data, "um", "fixed", costs, run.P["choice"], first, last)
    out["days_with_collateral_under_5pct"] = [(coin, str(b["day"]), b["margin_ratio"]) for coin, (book, _) in fixed.items() for b in book
                                              if b["margin_ratio"] is not None and b["margin_ratio"] < 0.05]
    (ROOT / "reports" / "verify.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
