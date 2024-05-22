import datetime as dt

import numpy as np
import polars as pl
import pytest
from conftest import LISTED, START, build, expiry, market

import study
from warehouse import frame

T = dt.datetime


def test_settlement_averages_the_index_and_is_not_the_last_price(con):
    price, last, minutes = con.execute("SELECT price, last_index, minutes FROM settlement WHERE series='um:BTCUSDT_210326'").fetchone()
    assert minutes == 60 and price != last
    assert price == pytest.approx(last / 1.0059 * (1 + 0.0001 * np.mean(range(60))))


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


def test_the_clean_market_has_no_holes_or_bad_prices(con):
    assert con.execute("SELECT sum(n) FROM quality WHERE check_name IN ('bad_timestamp','missing_bars','duplicate_rows','bad_ohlc')").fetchone()[0] == 0
