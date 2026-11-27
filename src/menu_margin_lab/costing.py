"""Plate costing."""
from __future__ import annotations


def unit_cost_usable(pack_cost: float, pack_qty: float, yield_pct: float = 1.0) -> float:
    """Cost per usable base unit: pack_cost / (pack_qty * yield_pct)."""
    return pack_cost / (pack_qty * yield_pct)


def plate_cost(lines: list[tuple[float, float]]) -> float:
    """Sum of quantity * unit cost over (quantity, unit_cost) recipe lines."""
    return sum(q * u for q, u in lines)


def net_price(price: float, tax_rate: float = 0.0, includes_tax: bool = False) -> float:
    """Price net of tax."""
    return price / (1 + tax_rate) if includes_tax else price


def food_cost_pct(cost: float, net: float) -> float | None:
    """Plate cost as a share of net price; None if net is zero."""
    return None if net == 0 else cost / net
