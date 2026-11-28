"""Plate costing."""
from __future__ import annotations

import pandas as pd

from menu_margin_lab.validation import DataError, row_no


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


def recipe_lines(ingredients: pd.DataFrame, recipes: pd.DataFrame) -> pd.DataFrame:
    """Return recipe lines with unit_cost and line_cost; unknown ingredients raise DataError."""
    unit = ingredients.set_index("ingredient_id")
    unit_cost = unit["pack_cost"] / (unit["pack_qty"] * unit["yield_pct"])
    unknown = ~recipes["ingredient_id"].isin(unit.index)
    if unknown.any():
        raise DataError([f"recipes row {row_no(int(i))}: unknown ingredient_id '{recipes.at[i, 'ingredient_id']}'"
                         for i in recipes.index[unknown]])
    lines = recipes.copy()
    lines["unit_cost"] = lines["ingredient_id"].map(unit_cost).astype(float)
    lines["line_cost"] = lines["quantity"] * lines["unit_cost"]
    return lines


def plate_costs(ingredients: pd.DataFrame, recipes: pd.DataFrame) -> pd.Series:
    """Recipe-based plate cost per item_id (sum of quantity x usable unit cost)."""
    return recipe_lines(ingredients, recipes).groupby("item_id")["line_cost"].sum()


def cost_breakdown(ingredients: pd.DataFrame, recipes: pd.DataFrame,
                   menu: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (items, lines): plate cost per item and the ingredient-level breakdown.

    With a menu, items also carry name, price, food_cost_pct and cm.
    """
    names = ingredients[["ingredient_id", "name", "base_unit"]].rename(columns={"name": "ingredient"})
    lines = recipe_lines(ingredients, recipes).merge(names, on="ingredient_id", how="left")
    lines = lines[["item_id", "ingredient_id", "ingredient", "base_unit", "quantity", "unit_cost", "line_cost"]]
    lines = lines.sort_values("item_id", kind="stable").reset_index(drop=True)
    items = lines.groupby("item_id")["line_cost"].sum().rename("plate_cost").reset_index()
    if menu is not None:
        items = items.merge(menu[["item_id", "name", "price"]], on="item_id", how="left")
        items["food_cost_pct"] = items["plate_cost"] / items["price"]
        items["cm"] = items["price"] - items["plate_cost"]
    return items, lines
