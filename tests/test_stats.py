
import numpy as np
import pytest
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests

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
