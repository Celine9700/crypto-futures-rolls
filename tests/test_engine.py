import datetime as dt

import pytest

import engine
import rules
import study

FREE = engine.Costs(0, 0, 0, {f"{v}:ALL:{k}": 0.0 for v in ("um", "cm") for k in ("front", "next", "perp")}, {"OTHER": 0.0})
CHOICE = {"roll_days": 7, "horizon": 60, "multiple": 1}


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


def test_a_roll_costs_exactly_two_trades(costs):
    market = days([100.0] * 6, {"A": [101.0] * 6, "B": [106.0] * 6})
    book, _ = engine.simulate(market, switch_on(3), costs)
    q = 0.75 * 1e6 * (1 - 0.001 - 0.0001 - 0.0005 - 0.0001) / 100
    assert book[3]["value"] - book[2]["value"] == pytest.approx(-q * (101 + 106) * 0.0006, rel=1e-9)


def test_inverse_profit_matches_the_hand_example():
    # $10,000 of face, short from 50,000 to 40,000: 10,000 * (1/40,000 - 1/50,000) = 0.05 coin, worth $2,000.
    market = days([50_000.0, 40_000.0], {"A": [50_000.0, 40_000.0]}, inverse=True)
    book, trades = engine.simulate(market, lambda *a: "A", FREE, capital=10_000.0, close_at_end=False)
    assert trades[1]["size"] == 10_000.0
    assert book[1]["futures"] == pytest.approx(0.05 * 40_000)
    assert book[1]["spot"] == pytest.approx(-2_000) and book[1]["value"] == pytest.approx(10_000)


def test_inverse_face_is_a_whole_number_of_contracts():
    book, trades = engine.simulate(days([333.0] * 3, {"A": [333.0] * 3}, inverse=True), lambda *a: "A", FREE, capital=10_050.0)
    assert trades[1]["size"] == 10_000.0


def test_settlement_uses_the_delivery_price_and_fee(costs):
    market = days([100.0, 100.0, 100.0], {"A": [102.0, 101.0, 100.5]}, expiry_at={"A": 2})
    book, trades = engine.simulate(market, lambda held, rows, day: held or (rows[0]["series"] if rows else None), costs)
    q = trades[1]["size"]
    assert [t["action"] for t in trades] == ["buy", "sell", "settle", "sell"]
    assert book[2]["futures"] == pytest.approx(q * 0.5) and book[2]["delivery"] == pytest.approx(-q * 100.5 * 0.0005)


def test_held_to_settlement_the_hedge_earns_the_opening_basis():
    market = days([100.0, 130.0, 80.0], {"A": [103.0, 131.0, 80.0]}, expiry_at={"A": 2})
    book, trades = engine.simulate(market, lambda held, rows, day: held or (rows[0]["series"] if rows else None), FREE)
    assert book[-1]["value"] - 1e6 == pytest.approx(trades[1]["size"] * 3.0)


def test_margin_is_restored_the_day_after_a_breach():
    path = [100.0, 130.0, 130.0, 130.0]
    book, trades = engine.simulate(days(path, {"A": path}), lambda *a: "A", FREE)
    assert book[1]["margin_ratio"] < engine.Margin().floor and book[1]["held"] == "A"
    assert [t["day"].day for t in trades if t["action"] == "resize"] == [3]
    assert book[2]["margin_ratio"] == pytest.approx(1 / 3)


def reference(days, holdings, q, costs):
    """A second, much simpler calculation: contract by contract, no daily account."""
    total = 0.0
    start = 0
    for i in range(1, len(days) + 1):
        if i == len(days) or holdings[i] != holdings[start]:
            name = holdings[start]
            stop = min(i, len(days) - 1)
            a = next(r for r in days[start]["contracts"] if r["series"] == name)
            b = next(r for r in days[stop]["contracts"] if r["series"] == name)
            total += q * (a["price"] - b["price"])
            total -= q * a["price"] * (costs.futures_fee + costs.half("um", "BTC", engine.kind_of(a)))
            total -= q * b["price"] * (costs.delivery_fee if b["is_expiry"] else costs.futures_fee + costs.half("um", "BTC", engine.kind_of(b)))
            start = i
    total += q * (days[-1]["spot"] - days[0]["spot"])
    return total - q * (days[0]["spot"] + days[-1]["spot"]) * (costs.spot_fee + costs.spot_half("BTC"))


@pytest.mark.parametrize("name", ["fixed", "settle", "volume", "carry"])
def test_account_agrees_with_a_contract_by_contract_calculation(name, data, costs, monkeypatch):
    monkeypatch.setattr(study, "PROTOCOL", {"margin": {"floor": -9.0, "ceiling": 99.0}, "carry_rule": {"min_days": 7, "min_volume_usd": {"um": 0, "cm": 0}}})
    path = study.live(data["um", "BTC"], last=dt.date(2021, 7, 1))
    book, trades = study.run(data, "um", name, costs, CHOICE, last=dt.date(2021, 7, 1))["BTC"]
    held = [b["held"] for b in book]
    held[-1] = held[-2]
    assert len(set(held)) >= 2 and None not in held
    assert book[-1]["value"] - 1e6 == pytest.approx(reference(path, held, trades[0]["size"], costs), abs=1e-4)


@pytest.mark.parametrize("venue", ["um", "cm"])
@pytest.mark.parametrize("name", ["fixed", "settle", "volume", "carry", "perp"])
def test_costs_are_the_only_difference_between_paid_and_free_runs(venue, name, data, costs, monkeypatch):
    monkeypatch.setattr(study, "PROTOCOL", {"margin": {}, "carry_rule": {"min_days": 7, "min_volume_usd": {"um": 0, "cm": 0}}})
    book, _ = study.run(data, venue, name, costs, CHOICE)["BTC"]
    for b in book:
        assert b["value"] - b["start_value"] == pytest.approx(sum(b[p] for p in engine.PARTS), abs=1e-6)
    assert sum(b["fees"] for b in book) < 0 and all(b["fees"] <= 0 and b["spread"] <= 0 and b["delivery"] <= 0 for b in book)


def test_funding_goes_to_the_short_when_the_rate_is_positive(data, monkeypatch):
    monkeypatch.setattr(study, "PROTOCOL", {"margin": {}})
    for venue in ("um", "cm"):
        book, _ = study.run(data, venue, "perp", FREE, CHOICE)["BTC"]
        # Three payments of 1 basis point a day on the short's value.
        share = 0.75 if venue == "um" else 1.0
        assert book[1]["funding"] == pytest.approx(3e-4 * share * 1e6, rel=0.03)
        assert book[0]["funding"] == 0


def test_rules():
    rows = [{"series": "A", "days_to_expiry": 7.0, "info_basis": 0.001, "info_volume": 5.0}, {"series": "B", "days_to_expiry": 98.0, "info_basis": 0.03, "info_volume": 6.0}]
    assert rules.fixed(7)("A", rows, None) == "B" and rules.fixed(6)("A", rows, None) == "A" and rules.fixed(7)(None, rows, None) == "B"
    assert rules.volume_crossover("A", rows, None) == "B" and rules.volume_crossover("B", rows[::-1], None) == "B"
    assert rules.to_settlement("A", rows, None) == "A"
    far = [dict(rows[0], days_to_expiry=90.0, info_basis=0.01), dict(rows[1], days_to_expiry=180.0, info_basis=0.04)]
    # Extra yield 4.06% a year for 60 days is 66.7 bps, against a 12 bp cost of moving.
    assert rules.carry(lambda r: 0.0006, 60, 1, 7, 0)("A", far, None) == "B"
    assert rules.carry(lambda r: 0.0006, 60, 6, 7, 0)("A", far, None) == "A"


def test_a_held_contract_that_stops_trading_is_kept(costs):
    path = [100.0] * 5
    market = days(path, {"A": path, "B": path})
    for d in market[2:4]:
        d["contracts"][1].update(info_basis=None, info_volume=0.0, can_trade=False)
    rule = rules.carry(lambda r: 0.0006, 60, 1, 7, 0)
    book, _ = engine.simulate(market, study.info_only(rule), costs)
    assert [b["held"] for b in book] == ["B", "B", "B", "B", None]
