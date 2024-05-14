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
