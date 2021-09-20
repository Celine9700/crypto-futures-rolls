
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
