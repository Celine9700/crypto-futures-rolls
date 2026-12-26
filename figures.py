"""Draw the two figures from the saved reports and the warehouse."""
import datetime as dt
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np

import run
import study
from warehouse import ROOT, build, frame

plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": 0.25, "figure.dpi": 150})


def growth():
    daily = json.loads((ROOT / "reports" / "test_daily.json").read_text())
    days = [dt.date.fromisoformat(d) for d in daily["um:fixed"]]
    fig, ax = plt.subplots(figsize=(9, 5))
    lines = [("um:carry", "Pick the contract by yield", "#D55E00", "-"), ("um:fixed", "Roll 7 days before expiry", "#0072B2", "-"),
             ("um:perp", "Short the perpetual instead", "#009E73", "--")]
    ends = []
    for key, label, colour, style in lines:
        y = (np.cumprod(1 + np.array(list(daily[key].values()))) - 1) * 100
        ax.plot(days, y, style, color=colour, lw=1.8)
        ends.append([y[-1], label, colour])
    bills = study.bill_returns([dt.datetime.combine(d, dt.time(8)) for d in days])
    y = (np.cumprod(1 + np.array(list(bills.values()))) - 1) * 100
    ax.plot(days, y, ":", color="#555555", lw=1.8)
    ends.append([y[-1], "Three-month US bills", "#555555"])
    ends.sort(key=lambda e: e[0])
    place = -9.0
    for value, label, colour in ends:
        place = max(value, place + 0.42)
        ax.text(days[-1] + dt.timedelta(days=8), place, f"{label}  {value:.1f}%", color=colour, va="center", fontsize=10)
    ax.axhline(0, color="black", lw=0.8)
    ax.set_xlim(days[0], days[-1])
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 5, 9)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.set_ylabel("Gain since 1 January 2025, after costs (%)")
    ax.set_title("Own the coin, short the future: BTC and ETH, test period", loc="left")
    fig.subplots_adjust(left=0.08, right=0.68, top=0.92, bottom=0.08)
    fig.savefig(ROOT / "figures" / "growth.png")


def curve():
    d = run.P["dates"]
    con = build(ROOT / "data" / "stage_2026-12-01", d["development_first"], d["test_last"])
    t = frame(con, """SELECT day, series, info_basis / days_to_expiry * 36500 AS yield, days_to_expiry AS left_days FROM panel
                      WHERE venue='um' AND coin='BTC' AND NOT is_expiry AND days_to_expiry >= 14 AND info_basis IS NOT NULL ORDER BY day, expiry""").to_dicts()
    f = frame(con, """SELECT day, avg(funding_rate) OVER (ORDER BY day ROWS 29 PRECEDING) * 36500 AS y FROM reference WHERE venue='um' AND coin='BTC' ORDER BY day""").to_dicts()
    fig, ax = plt.subplots(figsize=(9, 5))
    first = {}
    for r in t:
        first.setdefault(r["day"], []).append(r)
    near = [(k, v[0]["yield"]) for k, v in first.items()]
    far = [(k, v[1]["yield"]) for k, v in first.items() if len(v) > 1]
    begin = near[0][0]

    def line(points, *args, **kw):
        """Leave a gap where there is no contract to show."""
        xs, ys = [], []
        for x, y in points:
            if xs and (x - xs[-1]).days > 3:
                xs.append(xs[-1] + dt.timedelta(days=1))
                ys.append(np.nan)
            xs.append(x)
            ys.append(y)
        ax.plot(xs, ys, *args, **kw)
    line([(r["day"], r["y"]) for r in f if r["day"] >= begin], color="#009E73", lw=1.2, label="Perpetual funding, last 30 days")
    line(near, color="#0072B2", lw=1.3, label="Nearest dated contract")
    line(far, color="#D55E00", lw=1.3, label="Next dated contract")
    ax.axvline(dt.datetime(2025, 1, 1), color="black", lw=0.8, ls=":")
    ax.text(dt.datetime(2025, 1, 12), 50, "test period", fontsize=10)
    ax.axhline(0, color="black", lw=0.8)
    ax.set_ylabel("Yield of a hedged short, before costs (% a year)")
    ax.set_title("What bitcoin futures paid for being short", loc="left")
    ax.legend(frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(ROOT / "figures" / "curve.png")


if __name__ == "__main__":
    growth()
    curve()
