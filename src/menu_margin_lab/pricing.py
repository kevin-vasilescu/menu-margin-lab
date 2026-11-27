"""Capped price suggestions."""
from __future__ import annotations

import math
from dataclasses import dataclass

TOL = 1e-9


def ceil_to_step(value: float, step: float) -> float:
    """Round up to a multiple of step, guarding against float artifacts."""
    return round(math.ceil(round(value / step, 9)) * step, 2)


@dataclass(frozen=True)
class Suggestion:
    """A suggested price and its effects."""

    suggested_price: float
    suggested_food_cost_pct: float
    reaches_target: bool
    static_profit_uplift: float


def suggest_price(price: float, cost: float, units: float, target: float = 0.30,
                  max_increase: float = 0.15, round_to: float = 0.05, k: float = 1.0) -> Suggestion | None:
    """Suggest a price, or None if food cost is at or below target."""
    net = price / k
    if net <= 0 or cost / net <= target + TOL:
        return None
    raw = min(cost / target * k, price * (1 + max_increase))
    s = ceil_to_step(raw, round_to)
    pct = cost / (s / k)
    return Suggestion(s, pct, pct <= target + TOL, units * (s - price) / k)
