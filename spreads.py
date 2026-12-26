"""Measure quoted half-spreads from Binance best bid and ask files (development dates only).

Uses the hour before 08:00 UTC, when the study trades. Each quote is weighted
by how long it stood. Results go to reports/spreads.json.
"""
import datetime as dt
import hashlib
import io
import json
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from download import COINS, FILES, ROOT, expiry_of, get, listing

UM_DAYS = [dt.date(2023, m, 15) for m in range(6, 13)] + [dt.date(2024, m, 15) for m in (1, 2, 3)]
CM_DAYS = [dt.date(2023, 7, 15), dt.date(2023, 10, 15), dt.date(2024, 1, 15), dt.date(2024, 4, 15), dt.date(2024, 7, 15), dt.date(2024, 9, 16)]


def half_spread_bps(lines, day):
    """Time-weighted half-spread in basis points between 07:00 and 08:00 UTC."""
    start = int(dt.datetime.combine(day, dt.time(7), dt.timezone.utc).timestamp() * 1000)
    end = start + 3_600_000
    held = total = 0.0
    last_t = last_h = None
    for line in lines:
        f = line.split(b",")
        if not f[5].strip().isdigit():
            continue
        t = int(f[5])
        if t > end:
            break
        bid, ask = float(f[1]), float(f[3])
        if not 0 < bid <= ask:
            continue
        if last_t is not None and t > start:
            w = max(0, t - max(last_t, start))
            total += w * last_h
            held += w
        last_t, last_h = t, (ask - bid) / (ask + bid) * 1e4
    if last_t is not None and last_t < end:
        w = end - max(last_t, start)
        total += w * last_h
        held += w
    return total / held if held else None


def one(job):
    venue, symbol, day = job
    key = f"data/futures/{venue}/daily/bookTicker/{symbol}/{symbol}-bookTicker-{day}.zip"
    body = get(FILES + key)
    if body is None:
        return None
    if hashlib.sha256(body).hexdigest() != get(FILES + key + ".CHECKSUM").split()[0].decode():
        raise ValueError("bad checksum " + key)
    with zipfile.ZipFile(io.BytesIO(body)) as z, z.open(z.namelist()[0]) as f:
        value = half_spread_bps(f, day)
    days = None if symbol.endswith("PERP") else (expiry_of(symbol) - day).days
    row = {"venue": venue, "symbol": symbol, "date": str(day), "days_to_expiry": days, "half_spread_bps": value}
    print(row, flush=True)
    return row


def main():
    jobs = []
    for venue, days in (("um", UM_DAYS), ("cm", CM_DAYS)):
        for p in listing(f"data/futures/{venue}/daily/bookTicker/"):
            s = p.split("/")[-2]
            coin = s.split("USD")[0]
            dated = s[-6:].isdigit() and "BUSD" not in s
            if coin not in COINS or not (dated or (venue == "cm" and s.endswith("PERP"))):
                continue
            jobs += [(venue, s, d) for d in days if not dated or 0 < (expiry_of(s) - d).days < 190]
    with ThreadPoolExecutor(2) as pool:
        rows = [r for r in pool.map(one, jobs) if r and r["half_spread_bps"] is not None]
    groups = defaultdict(list)
    for r in rows:
        kind = "perp" if r["days_to_expiry"] is None else "front" if r["days_to_expiry"] <= 95 else "next"
        coin = r["symbol"].split("USD")[0]
        for c in (coin, "ALL"):
            groups[f"{r['venue']}:{c}:{kind}"].append(r["half_spread_bps"])
    summary = {k: {"n": len(v), "median_bps": round(float(np.median(v)), 4), "mean_bps": round(float(np.mean(v)), 4),
                   "max_bps": round(max(v), 4)} for k, v in sorted(groups.items())}
    (ROOT / "reports" / "spreads.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
