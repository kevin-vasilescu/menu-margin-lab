"""Repricing simulator (constant elasticity; an assumption-driven estimate)."""
from __future__ import annotations


def reprice_item(units: float, price: float, new_price: float, cost: float,
                 elasticity: float = -1.2, k: float = 1.0) -> dict[str, float]:
    """Apply q' = q * (p'/p)^e and return new units, revenue and gross profit."""
    q = units * (new_price / price) ** elasticity
    return {"units": q, "revenue": q * new_price / k, "gross_profit": q * (new_price / k - cost)}


def variance(theoretical: float, actual: float) -> tuple[float, float | None]:
    """Actual minus theoretical cost and its percentage; pct None if theoretical is 0."""
    d = actual - theoretical
    return d, (None if theoretical == 0 else d / theoretical)
