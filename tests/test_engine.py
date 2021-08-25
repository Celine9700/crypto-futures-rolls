import datetime as dt

import pytest

import engine
import rules

FREE = engine.Costs(0, 0, 0, {f"{v}:ALL:{k}": 0.0 for v in ("um", "cm") for k in ("front", "next", "perp")}, {"OTHER": 0.0})


def days(spots, prices, inverse=False, expiry_at=None):
    """prices: {name: [price per day]}, None when the contract is not visible."""
    out = []
    for i, s in enumerate(spots):
        rows = [{"series": n, "days_to_expiry": (expiry_at or {}).get(n, 100 + 100 * k) - i, "info_basis": 0.0, "info_volume": 1.0,
                 "is_expiry": (expiry_at or {}).get(n) == i, "price": p[i], "can_trade": True, "multiplier": 100 if inverse else 1}
                for k, (n, p) in enumerate(prices.items()) if p[i] is not None]
        out.append({"day": dt.datetime(2021, 1, 1, 8) + dt.timedelta(days=i), "venue": "cm" if inverse else "um", "coin": "BTC", "inverse": inverse,
                    "spot": s, "spot_fresh": True, "funding_linear": 0.0, "funding_inverse": 0.0, "contracts": rows})
    return out


def switch_on(day_number, first="A", second="B"):
    return lambda held, rows, day: second if (day - dt.datetime(2021, 1, 1, 8)).days >= day_number else first


def test_a_stitched_jump_is_never_profit():
    # Nothing moves, but the next contract costs 5% more than the current one.
    market = days([100.0] * 6, {"A": [101.0] * 6, "B": [106.0] * 6})
    book, trades = engine.simulate(market, switch_on(3), FREE)
    assert [b["value"] for b in book] == [1_000_000.0] * 6
    assert [t["action"] for t in trades] == ["buy", "sell", "buy back", "sell", "buy back", "sell"]
