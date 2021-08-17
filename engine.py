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
