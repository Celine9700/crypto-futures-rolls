"""A small invented market for the offline tests. No number here is a finding."""
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import study  # noqa: E402
import warehouse  # noqa: E402

UTC = dt.timezone.utc
START = dt.datetime(2021, 1, 1, tzinfo=UTC)
LISTED = {"210326": dt.datetime(2021, 1, 1, tzinfo=UTC), "210625": dt.datetime(2021, 1, 5, 8, tzinfo=UTC), "210924": dt.datetime(2021, 3, 26, 8, tzinfo=UTC)}
HOURS = 24 * 200


def ms(t):
    return int(t.timestamp() * 1000)


def expiry(code):
    return dt.datetime.strptime(code, "%y%m%d").replace(hour=8, tzinfo=UTC)


def market(change_from=None, seed=3):
    """Raw frames in the archive's shape. From change_from on, every price and volume is altered."""
    rng = np.random.default_rng(seed)
    spot = 30_000 * np.exp(np.cumsum(rng.normal(0, 0.004, HOURS)))
    wobble = rng.normal(0, 0.0004, (8, HOURS))
    volume = rng.uniform(100, 900, (8, HOURS))
    times = np.array([ms(START + dt.timedelta(hours=i)) for i in range(HOURS)])
    if change_from is not None:
        late = times >= ms(change_from)
        spot[late] *= np.linspace(1.3, 2.0, late.sum())
        wobble[:, late] += rng.normal(0.01, 0.02, (8, late.sum()))
        volume[:, late] = volume[::-1, late] * 5
    bars, k = [], 0

    def add(series, kind, close, vol, keep, unit=1):
        bars.append(pl.DataFrame({"series": series, "kind": kind, "raw_time": times[keep] * unit, "open": close[keep], "high": close[keep] * 1.001,
                                  "low": close[keep] * 0.999, "close": close[keep], "volume": vol[keep], "quote_volume": vol[keep] * close[keep]}))
    every = np.ones(HOURS, bool)
    add("um:BTCUSDT:spot", "spot", spot, volume[0], every, unit=1000)      # microseconds, like spot files from 2025
    add("cm:BTCUSD:index", "index", spot * 0.9995, volume[0] * 0, every)
    add("um:BTCUSDT:perp", "perp", spot * (1 + wobble[1]), volume[1], every)
    add("cm:BTCUSD:perp", "perp", spot * (1 + wobble[1]), volume[1], every)
    for venue, pair in (("um", "BTCUSDT"), ("cm", "BTCUSD")):
        for code, listed in LISTED.items():
            left = (ms(expiry(code)) - times) / 86_400_000 / 365
            rate = 0.05 + 0.05 * (code == "210625") + 0.08 * (code == "210924")
            close = spot * np.exp(rate * np.maximum(left, 0) + wobble[2 + k % 6])
            keep = (times >= ms(listed)) & (times < ms(expiry(code)) + 5 * 3_600_000)   # five placeholder bars after expiry
            add(f"{venue}:{pair}_{code}", "dated", close, volume[2 + k % 6], keep)
            k += 1
    minutes = []
    for venue, pair in (("um", "BTCUSDT"), ("cm", "BTCUSD")):
        for code in LISTED:
            e = expiry(code)
            i = int((e - START).total_seconds() // 3600)
            if i >= HOURS:
                continue
            for m in range(60):
                minutes.append((f"{venue}:{pair}", ms(e - dt.timedelta(minutes=60 - m)), *[spot[i - 1] * (1 + 0.0001 * m)] * 2))
    fund = [(f"{v}:{p}:perp", t + 3, 0.0001) for v, p in (("um", "BTCUSDT"), ("cm", "BTCUSD")) for t in times[::8]]
    return (pl.concat(bars), pl.DataFrame(minutes, schema=["series", "raw_time", "open", "close"], orient="row"),
            pl.DataFrame(fund, schema=["series", "raw_time", "rate"], orient="row"))


def build(folder, frames, last="2021-07-10"):
    folder.mkdir(parents=True, exist_ok=True)
    for name, f in zip(("bars", "index_1m", "funding"), frames):
        f.write_parquet(folder / f"{name}.parquet")
    return warehouse.build(folder, "2021-01-02", last)


@pytest.fixture(scope="session")
def con(tmp_path_factory):
    return build(tmp_path_factory.mktemp("market"), market())


@pytest.fixture(scope="session")
def data(con):
    return study.load_days(con)


@pytest.fixture
def costs():
    return study.engine.Costs(0.0005, 0.001, 0.0005, {f"{v}:ALL:{k}": 1.0 for v in ("um", "cm") for k in ("front", "next", "perp")}, {"OTHER": 1.0})
