import calendar
import datetime as dt
import json
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from conftest import LISTED, START, build, expiry, market

import download
import study
from warehouse import frame

T = dt.datetime


def names(con, sql):
    return {r[0] for r in con.execute(sql).fetchall()}


def test_contract_is_invisible_until_its_first_bar_has_closed(con):
    before = names(con, "SELECT series FROM contracts_asof(TIMESTAMP '2021-01-05 08:59:00')")
    after = names(con, "SELECT series FROM contracts_asof(TIMESTAMP '2021-01-05 09:00:00')")
    assert "um:BTCUSDT_210625" not in before and "um:BTCUSDT_210625" in after


def test_no_asof_query_ever_returns_an_unlisted_or_expired_contract(con):
    for hour in range(0, 24 * 195, 37):
        t = START.replace(tzinfo=None) + dt.timedelta(hours=hour)
        for (series, known_at) in con.execute("SELECT series, price_known_at FROM curve_asof(?::TIMESTAMP)", [t]).fetchall():
            code = series[-6:]
            assert LISTED[code].replace(tzinfo=None) < t < expiry(code).replace(tzinfo=None) and known_at <= t


def test_panel_information_ends_one_hour_before_the_trade(con):
    assert con.execute("""SELECT count(*) FROM panel p JOIN contracts c USING (series)
                          WHERE c.known_at > p.day - INTERVAL 1 HOUR""").fetchone()[0] == 0
    # Recompute one day's basis by hand.
    day, series = T(2021, 2, 10, 8), "um:BTCUSDT_210326"
    b = frame(con, f"SELECT event_time, close, volume, quote_volume FROM bars WHERE series='{series}'")
    s = frame(con, "SELECT event_time, close AS spot FROM bars WHERE series='um:BTCUSDT:spot'")
    j = b.join(s, on="event_time").filter(pl.col("event_time").is_between(day - dt.timedelta(hours=25), day - dt.timedelta(hours=2)))
    assert len(j) == 24
    got = con.execute("SELECT info_basis, info_volume FROM panel WHERE day=? AND series=?", [day, series]).fetchone()
    assert got == pytest.approx(((j["close"] / j["spot"]).log().mean(), j["quote_volume"].sum()))


def test_both_timestamp_units_land_on_the_same_hours(con):
    q = dict(con.execute("SELECT series, n FROM quality WHERE check_name='microsecond_rows'").fetchall())
    assert q["um:BTCUSDT:spot"] == 24 * 200 and q["um:BTCUSDT:perp"] == 0
    assert con.execute("SELECT sum(n) FROM quality WHERE check_name IN ('bad_timestamp','missing_bars','duplicate_rows','bad_ohlc')").fetchone()[0] == 0


def test_quality_checks_find_planted_faults(tmp_path):
    bars, minute, fund = market()
    s = "um:BTCUSDT_210326"
    t0 = bars.filter(pl.col("series") == s)["raw_time"][0]
    is_s, hour = pl.col("series") == s, (pl.col("raw_time") - t0) // 3_600_000
    bars = bars.filter(~(is_s & hour.is_between(100, 104)))                                       # five missing bars
    bars = bars.with_columns(volume=pl.when(is_s & hour.is_between(200, 229)).then(0.0).otherwise("volume"))
    bars = bars.with_columns([pl.when(is_s & hour.is_between(200, 229)).then(30_000.0).otherwise(c).alias(c) for c in ("open", "high", "low", "close")])
    bars = pl.concat([bars, bars.filter(is_s & (hour == 50))])                                    # one duplicate
    bars = bars.filter(~pl.col("series").is_in(["cm:BTCUSD_210625"]))                             # a contract goes missing
    con = build(tmp_path / "m", (bars, minute, fund))
    q = {k: n for k, n in con.execute(f"SELECT check_name, n FROM quality WHERE series='{s}'").fetchall()}
    assert (q["missing_bars"], q["zero_volume"], q["stale_price"], q["duplicate_rows"], q["bars_after_expiry"]) == (5, 30, 30, 1, 5)
    assert con.execute("SELECT venue, coin, expiry FROM missing_contracts").fetchall() == [("cm", "BTC", T(2021, 6, 25, 8))]


def test_a_contract_closed_early_is_settled_then_and_not_carried_at_a_dead_price(tmp_path, costs, monkeypatch):
    bars, minute, fund = market()
    stop = int(dt.datetime(2021, 4, 20, 10, tzinfo=dt.timezone.utc).timestamp() * 1000)
    dead = (pl.col("series") == "cm:BTCUSD_210625") & (pl.col("raw_time") >= stop)
    last = bars.filter((pl.col("series") == "cm:BTCUSD_210625") & (pl.col("raw_time") < stop))["close"][-1]
    bars = bars.with_columns(volume=pl.when(dead).then(0.0).otherwise("volume")).with_columns(
        [pl.when(dead).then(last).otherwise(c).alias(c) for c in ("open", "high", "low", "close")])
    con = build(tmp_path / "m", (bars, minute, fund))
    rows = con.execute("SELECT day, is_expiry, price FROM panel WHERE series='cm:BTCUSD_210625' ORDER BY day DESC LIMIT 2").fetchall()
    index = con.execute("SELECT (open + close) / 2 FROM bars WHERE series='cm:BTCUSD:index' AND event_time=TIMESTAMP '2021-04-20 09:00:00'").fetchone()[0]
    assert rows[0] == (T(2021, 4, 21, 8), True, pytest.approx(index)) and rows[1][:2] == (T(2021, 4, 20, 8), False)
    assert con.execute("SELECT sum(n) FROM quality WHERE check_name='stopped_early'").fetchone()[0] == 1
    monkeypatch.setattr(study, "PROTOCOL", {"margin": {}})
    book, trades = study.run(study.load_days(con), "cm", "settle", costs, {})["BTC"]
    assert [str(t["day"].date()) for t in trades if t["action"] == "settle"] == ["2021-03-26", "2021-04-21"]
    # The next contract is still a full hedge, so nothing jumps.
    assert max(abs(b["ret"]) for b in book[60:]) < 0.02


def test_archive_symbols_expire_on_the_last_friday_of_a_quarter():
    symbols = json.loads((Path(__file__).parent / "fixtures" / "symbols.json").read_text())
    assert len(symbols) > 200
    for s in symbols:
        d = download.expiry_of(s)
        last = calendar.monthrange(d.year, d.month)[1]
        assert d.month in (3, 6, 9, 12) and d.weekday() == 4 and d.day + 7 > last, s


def test_settlement_averages_the_index_and_is_not_the_last_price(con):
    p = con.execute("SELECT price, price_30m, price_60m, last_index, minutes FROM settlement WHERE series='um:BTCUSDT_210326'").fetchone()
    base = p[3] / 1.0059
    assert p[4] == 60 and p[0] == p[2] != p[3]
    assert p[1] == pytest.approx(base * (1 + 0.0001 * np.mean(range(30, 60))))
    assert p[2] == pytest.approx(base * (1 + 0.0001 * np.mean(range(60))))


@pytest.mark.parametrize("code, right, wrong", [("240927", slice(0, 60), slice(30, 60)), ("241227", slice(30, 60), slice(0, 60))])
def test_settlement_window_matches_published_prices_on_both_sides_of_the_rule_change(code, right, wrong):
    # Real BTCUSDT index minutes. The window was one hour until November 2024 and is 30 minutes since.
    f = json.loads((Path(__file__).parent / "fixtures" / "settlement.json").read_text())[code]
    middle = (np.array(f["opens"]) + np.array(f["closes"])) / 2
    assert len(middle) == 60
    assert abs(middle[right].mean() / f["official"] - 1) < 1e-4
    assert abs(middle[wrong].mean() / f["official"] - 1) > 2e-4
    assert abs(f["closes"][-1] / f["official"] - 1) > 5e-4


def test_continuous_series(con):
    c = frame(con, "SELECT * FROM continuous('um', 'BTC', 7)")
    rolls = c.filter("rolled")
    assert rolls["day"].to_list() == [T(2021, 3, 19, 8), T(2021, 6, 18, 8)]
    price = dict(((r[0], r[1]), r[2]) for r in con.execute("SELECT day, series, price FROM panel WHERE venue='um'").fetchall())
    for prev, now in zip(c.iter_rows(named=True), c[1:].iter_rows(named=True)):
        actual_new, actual_old = price[now["day"], prev["series"]], price[prev["day"], prev["series"]]
        assert now["difference_adjusted"] - prev["difference_adjusted"] == pytest.approx(actual_new - actual_old, abs=1e-6)
        assert now["ratio_adjusted"] / prev["ratio_adjusted"] == pytest.approx(actual_new / actual_old)
    assert c["unadjusted"][-1] == c["difference_adjusted"][-1] == c["ratio_adjusted"][-1]


def test_changing_the_future_does_not_move_past_decisions(tmp_path, data, costs, monkeypatch):
    monkeypatch.setattr(study, "PROTOCOL", {"margin": {}, "carry_rule": {"min_days": 7, "min_volume_usd": {"um": 0, "cm": 0}}})
    choice = {"roll_days": 7, "horizon": 60, "multiple": 1}
    # Prices known at 07:00 on this day are untouched. Everything from the 07:00 bar on is changed.
    day = T(2021, 3, 10, 8)
    changed = study.load_days(build(tmp_path / "m", market(change_from=dt.datetime(2021, 3, 10, 7, tzinfo=dt.timezone.utc))))
    moved = 0
    for venue in ("um", "cm"):
        for name in ("fixed", "settle", "volume", "carry"):
            a = study.run(data, venue, name, costs, choice)["BTC"][0]
            b = study.run(changed, venue, name, costs, choice)["BTC"][0]
            past = [(x["held"], y["held"]) for x, y in zip(a, b) if x["day"] <= day]
            assert len(past) > 60 and all(x == y for x, y in past), (venue, name)
            moved += [x["held"] for x in a] != [y["held"] for y in b]
            assert [x["value"] for x in a if x["day"] < day] == [y["value"] for y in b if y["day"] < day]
    assert moved > 0      # the change was large enough to alter later decisions
