import datetime as dt

import numpy as np
import pytest
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests

import pairs
import predict
import stats


def test_hac_and_holm_agree_with_statsmodels():
    rng = np.random.default_rng(1)
    x = np.cumsum(rng.normal(size=400)) * 0.1
    y = 0.3 * x + np.convolve(rng.normal(size=409), np.ones(10), "valid")
    ours = stats.hac(x, y, 14)
    theirs = sm.OLS(y, sm.add_constant(x)).fit(cov_type="HAC", cov_kwds={"maxlags": 14})
    assert (ours["slope"], ours["se"], ours["p"]) == pytest.approx((theirs.params[1], theirs.bse[1], theirs.pvalues[1]))
    p = [0.01, 0.04, 0.03, 0.2]
    assert stats.holm(p) == pytest.approx(multipletests(p, method="holm")[1])


def test_block_bootstrap_is_wider_than_an_independent_one_for_persistent_data():
    rng = np.random.default_rng(2)
    x = np.convolve(rng.normal(size=1019), np.ones(20), "valid")
    assert stats.mean_test(x, 40, 2000)["se"] > 3 * stats.mean_test(x, 1, 2000)["se"]


def test_out_of_sample_forecast_ignores_the_future():
    rng = np.random.default_rng(4)
    x, y = rng.normal(size=300), rng.normal(size=300)
    base = stats.out_of_sample(x, y, 10, 100)
    assert base["r2_vs_mean"] < 0.05
    z = 2 * x + 0.01 * y
    assert stats.out_of_sample(x, z, 10, 100)["r2_vs_mean"] > 0.99
    # A return ending after the decision must not be in the fit: change only y[90:], the first forecast (row 110) uses rows 0 to 99.
    late = z.copy()
    late[100:] = 1e6
    first = stats.out_of_sample(x[:111], late[:111], 10, 100)
    assert first["n"] == 1
    assert first["r2_vs_zero"] == pytest.approx(1 - ((1e6 - 2 * x[110]) / 1e6) ** 2, abs=1e-6)


def test_features_and_outcomes_line_up(data):
    days = data["um", "BTC"]
    f, y = predict.features(days), predict.outcomes(days, 7)
    i = 40
    d, e = days[i], days[i + 7]
    price = [{r["series"]: r["price"] for r in z["contracts"]} for z in (d, e)]
    a, b = [r["series"] for r in d["contracts"]][:2]
    assert y["spread"][i] == pytest.approx(np.log(price[1][b] / price[0][b]) - np.log(price[1][a] / price[0][a]))
    assert y["hedged"][i] == pytest.approx(np.log(e["spot"] / d["spot"]) - np.log(price[1][a] / price[0][a]))
    assert f["change"][i] == pytest.approx(f["level"][i] - f["level"][i - 7])
    assert f["slope"][i] == pytest.approx(0.05, abs=0.01)     # the invented market has yields of 5% and 10%


def test_gap_trades_use_only_earlier_hours():
    rng = np.random.default_rng(5)
    near = np.cumsum(rng.normal(0, 0.005, 1500))
    gap = np.zeros(1500)
    for i in range(1, 1500):
        gap[i] = 0.9 * gap[i - 1] + rng.normal(0, 0.001)
    full = pairs.trade_gap(near, near + gap, 0.0)
    short = pairs.trade_gap(near[:1200], (near + gap)[:1200], 0.0)
    assert len(full) > len(short) > 3 and full[:len(short) - 1] == short[:-1]
    assert sum(t["gross"] for t in full) > 0
    paid = pairs.trade_gap(near, near + gap, 0.0006)
    assert paid[0]["gross"] - paid[0]["net"] == pytest.approx(2 * 0.0006 * (1 + abs(paid[0]["beta"])))
