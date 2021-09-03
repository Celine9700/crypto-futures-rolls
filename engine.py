"""Simulate one account that owns a coin and is short one futures contract.

Two kinds of contract are modelled exactly:
  linear  (USDT-margined): profit in dollars, short q coins earns q * (old - new).
  inverse (coin-margined): each contract is worth a fixed number of dollars and
          profit is paid in coin, short face F earns F * (1/new - 1/old) coins.

Profit only ever comes from the contract actually held. Every day the change in
account value must equal the sum of its explained parts, or the run stops.
"""
from dataclasses import dataclass, field

PARTS = ("spot", "futures", "funding", "fees", "spread", "delivery")


@dataclass
class Costs:
    futures_fee: float
    spot_fee: float
    delivery_fee: float
    half_spread: dict = field(default_factory=dict)   # bps by "venue:coin:kind"
    spot_half_spread: dict = field(default_factory=dict)
    spread_multiple: float = 1.0

    def half(self, venue, coin, kind):
        table = self.half_spread
        value = table.get(f"{venue}:{coin}:{kind}", table.get(f"{venue}:ALL:{kind}"))
        if value is None:
            raise KeyError(f"no spread for {venue}:{coin}:{kind}")
        return value * self.spread_multiple / 1e4

    def spot_half(self, coin):
        return self.spot_half_spread.get(coin, self.spot_half_spread["OTHER"]) * self.spread_multiple / 1e4


@dataclass
class Margin:
    """Share of the account held as cash collateral for a USDT-margined short."""
    spot_share: float = 0.75
    floor: float = 0.20
    ceiling: float = 0.60
    drift: float = 0.05   # coin-margined: allowed gap between coin value and short face


def kind_of(row):
    if row["days_to_expiry"] is None:
        return "perp"
    return "front" if row["days_to_expiry"] <= 95 else "next"


def simulate(days, rule, costs, margin=Margin(), capital=1_000_000.0, close_at_end=True):
    """days: list of dicts with day, venue, coin, inverse, spot, spot_fresh, funding_linear,
    funding_inverse and contracts, a list of rows for the contracts visible that day.

    rule(held, rows, day) names the contract to hold, or None. It sees only the
    info_* columns, days_to_expiry and the series names.
    """
    cash, coins, short, held = capital, 0.0, 0.0, None   # short: coins (linear) or dollars of face (inverse)
    last_price = last_spot = None
    resize = False
    book, trades = [], []
    value = capital
    for i, d in enumerate(days):
        inverse, spot, coin, venue = d["inverse"], d["spot"], d["coin"], d["venue"]
        rows = {r["series"]: r for r in d["contracts"]}
        part = dict.fromkeys(PARTS, 0.0)

        def pay(dollars, name):
            nonlocal cash, coins
            part[name] -= dollars
            if inverse and coins > 0:
                coins -= dollars / spot
            else:
                cash -= dollars

        def trade_future(row, size, action):
            """size: absolute traded amount, in coins (linear) or dollars of face (inverse)."""
            # An inverse contract's fee is face / price coins, converted at the spot index.
            notional = size / row["price"] * spot if inverse else size * row["price"]
            pay(notional * costs.futures_fee, "fees")
            pay(notional * costs.half(venue, coin, kind_of(row)), "spread")
            trades.append({"day": d["day"], "series": row["series"], "action": action, "size": size, "price": row["price"],
                           "short_after": 0.0 if action == "buy back" else size if action == "sell" else None})

        def trade_spot(quantity):
            nonlocal cash, coins
            cash -= quantity * spot
            coins += quantity
            dollars = abs(quantity) * spot
            part["fees"] -= dollars * costs.spot_fee
            part["spread"] -= dollars * costs.spot_half(coin)
            cash -= dollars * (costs.spot_fee + costs.spot_half(coin))
            trades.append({"day": d["day"], "series": "spot", "action": "buy" if quantity > 0 else "sell", "size": abs(quantity), "price": spot})

        # 1. Mark yesterday's holdings to today's prices.
        if last_spot is not None:
            part["spot"] = coins * (spot - last_spot)
        if held is not None:
            row = rows[held]
            if row["price"] is None:
                raise ValueError(f"no price for {held} on {d['day']}")
            if inverse:
                gain = short * (1 / row["price"] - 1 / last_price)
                paid = short * d["funding_inverse"] if row["days_to_expiry"] is None else 0.0
                coins += gain + paid
                part["futures"], part["funding"] = gain * spot, paid * spot
            else:
                part["futures"] = short * (last_price - row["price"])
                part["funding"] = short * d["funding_linear"] if row["days_to_expiry"] is None else 0.0
                cash += part["futures"] + part["funding"]
            last_price = row["price"]
            # 2. Settle at the delivery price on the expiry day.
            if row.get("is_expiry"):
                notional = short / row["price"] * spot if inverse else short * row["price"]
                pay(notional * costs.delivery_fee, "delivery")
                trades.append({"day": d["day"], "series": held, "action": "settle", "size": short, "price": row["price"], "short_after": 0.0})
                held, short, last_price = None, 0.0, None

        # 3. Ask the rule, then trade at 08:00 if both sides printed a price in the last hour.
        # A contract with no trade in the last 24 hours has no basis. It can be kept but not entered.
        visible = [r for r in d["contracts"] if not r.get("is_expiry") and (r["info_basis"] is not None or r["series"] == held)]
        want = rule(held, visible, d["day"])
        end = close_at_end and i == len(days) - 1
        if end:
            want = None
        ok = want is None or (rows[want]["can_trade"] and d["spot_fresh"])
        if held is not None and want != held and not (rows[held]["can_trade"] or end):
            ok = False
        if held is None and want is not None and not ok and coins > 0:
            want, ok = None, True      # nothing to hedge with today: do not carry an open position
        if want != held or (want is None and coins > 0):
            if ok:
                if held is not None:
                    trade_future(rows[held], short, "buy back")
                    held, short = None, 0.0
                if want is None and coins > 0:
                    trade_spot(-coins)
                elif want is not None:
                    row = rows[want]
                    if coins <= 0:
                        equity = cash
                        load = costs.spot_fee + costs.spot_half(coin) + costs.futures_fee + costs.half(venue, coin, kind_of(row))
                        share = 1.0 if inverse else margin.spot_share
                        trade_spot(share * equity * (1 - load) / spot)
                    if inverse:
                        step = row["multiplier"]
                        short = float(int(coins * spot / step) * step)
                    else:
                        short = coins
                    trade_future(row, short, "sell")
                    held = want
                    resize = False
                last_price = rows[held]["price"] if held else None
        elif held is not None and resize and rows[held]["can_trade"] and d["spot_fresh"]:
            # 4. Restore the target size. The breach was seen a day earlier.
            row = rows[held]
            if inverse:
                new = float(int(coins * spot / row["multiplier"]) * row["multiplier"])
            else:
                new = margin.spot_share * (cash + coins * spot) / spot
                trade_spot(new - coins)
            trade_future(row, abs(new - short), "resize")
            trades[-1]["short_after"] = float(new)
            short = coins if not inverse else new
            resize = False

        # 5. Books must balance.
        new_value = cash + coins * spot
        gap = new_value - value - sum(part.values())
        if abs(gap) > 1e-6 * max(1.0, capital / 1e6):
            raise AssertionError(f"books differ by {gap} on {d['day']}")
        if held is not None:
            ratio = cash / (short * last_price) if not inverse else abs(coins * spot / short - 1)
            resize = resize or (not margin.floor <= ratio <= margin.ceiling if not inverse else ratio > margin.drift)
        else:
            ratio = None
        ret = new_value / value - 1
        book.append({"day": d["day"], "value": new_value, "ret": ret, "held": held, "margin_ratio": ratio, "start_value": value, **part})
        value, last_spot = new_value, spot
    return book, trades
