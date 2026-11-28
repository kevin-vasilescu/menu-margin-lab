"""End-to-end analysis of a menu, its costs and its sales."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from menu_margin_lab.classification import ACTIONS, classify_item, popularity_threshold
from menu_margin_lab.config import Config
from menu_margin_lab.costing import plate_costs
from menu_margin_lab.models import MenuResult
from menu_margin_lab.pricing import suggest_price
from menu_margin_lab.validation import DataError, row_no

MIN_DAYS = 14
COST_MISMATCH = 0.05


def _costs(menu: pd.DataFrame, ingredients: pd.DataFrame | None, recipes: pd.DataFrame | None,
           warnings: list[str]) -> pd.DataFrame:
    df = menu.copy()
    if recipes is not None and ingredients is not None:
        df["recipe_cost"] = df["item_id"].map(plate_costs(ingredients, recipes))
        extra = sorted(set(recipes["item_id"]) - set(df["item_id"]))
        if extra:
            warnings.append(f"Recipes for items not on the menu were ignored: {', '.join(extra)}")
    else:
        df["recipe_cost"] = np.nan
    missing = df["plate_cost"].isna() & df["recipe_cost"].isna()
    if missing.any():
        raise DataError([f"menu row {row_no(int(i))}: item '{df.at[i, 'item_id']}' has neither plate_cost nor a recipe"
                         for i in df.index[missing]])
    both = df["plate_cost"].notna() & df["recipe_cost"].notna()
    off = both & ((df["plate_cost"] - df["recipe_cost"]).abs() > COST_MISMATCH * df["plate_cost"].abs() + 1e-12)
    for i in df.index[off]:
        warnings.append(f"{df.at[i, 'item_id']}: menu plate_cost {df.at[i, 'plate_cost']:.2f} differs from recipe cost "
                        f"{df.at[i, 'recipe_cost']:.2f} by more than 5%; the menu value is used")
    df["cost_source"] = np.where(df["plate_cost"].notna(), "menu", "recipe")
    df["plate_cost"] = df["plate_cost"].fillna(df["recipe_cost"])
    return df.drop(columns="recipe_cost")


def analyze(menu: pd.DataFrame, sales: pd.DataFrame, ingredients: pd.DataFrame | None = None,
            recipes: pd.DataFrame | None = None, config: Config = Config()) -> MenuResult:
    """Cost, classify and price-check every menu item.

    Args:
        menu: Output of load_menu.
        sales: Output of load_sales.
        ingredients: Output of load_ingredients (needed with recipes).
        recipes: Output of load_recipes.
        config: Analysis settings; as_of defaults to the latest sales date.

    Returns:
        A MenuResult.

    Raises:
        DataError: If an item has no cost source or a recipe uses an unknown ingredient.
    """
    warnings: list[str] = []
    as_of = pd.Timestamp(config.as_of) if config.as_of else sales["date"].max()
    start = as_of - pd.Timedelta(days=config.lookback_days)
    config = replace(config, as_of=as_of.date())
    known = sales["item_id"].isin(menu["item_id"])
    in_window = (sales["date"] > start) & (sales["date"] <= as_of)
    counts = {"in_window": int((in_window & known).sum()), "before_window": int((sales["date"] <= start).sum()),
              "after_as_of": int((sales["date"] > as_of).sum()), "unknown_items": int((in_window & ~known).sum())}
    if counts["unknown_items"]:
        names = ", ".join(sorted(set(sales.loc[in_window & ~known, "item_id"])))
        warnings.append(f"{counts['unknown_items']} sales row(s) for unknown items were ignored: {names}")
    if counts["after_as_of"]:
        warnings.append(f"{counts['after_as_of']} sales row(s) dated after as_of were ignored")
    if counts["before_window"]:
        warnings.append(f"{counts['before_window']} sales row(s) before the window were ignored")
    days = sales.loc[in_window & known, "date"].nunique()
    if days < MIN_DAYS:
        warnings.append(f"Only {days} day(s) of sales in the window; fewer than {MIN_DAYS} makes results unreliable")
    if config.tax_rate and not config.prices_include_tax:
        warnings.append("tax_rate is set but prices_include_tax is false; prices are treated as net")

    df = _costs(menu, ingredients, recipes, warnings)
    units = sales[in_window & known].groupby("item_id")["quantity"].sum()
    df["units"] = df["item_id"].map(units).fillna(0.0)
    k = config.k
    df["net_price"] = df["price"] / k
    df["cm"] = df["net_price"] - df["plate_cost"]
    df["food_cost_pct"] = df["plate_cost"] / df["net_price"]
    df["revenue"] = df["units"] * df["net_price"]
    df["cost"] = df["units"] * df["plate_cost"]
    df["gross_profit"] = df["units"] * df["cm"]
    for i in df.index[df["cm"] < 0]:
        warnings.append(f"{df.at[i, 'item_id']}: plate cost exceeds net price (negative margin)")
    for i in df.index[df["plate_cost"] == 0]:
        warnings.append(f"{df.at[i, 'item_id']}: plate cost is zero")

    key = df["category"] if config.scope == "category" else pd.Series("ALL", index=df.index)
    grp = df.groupby(key)
    q = grp["units"].transform("sum")
    n = grp["units"].transform("size")
    df["mix"] = (df["units"] / q).where(q > 0)
    df["threshold"] = config.popularity_factor / n
    df["cm_avg"] = (df["units"] * df["cm"]).groupby(key).transform("sum").div(q).where(q > 0)
    df["class"] = [classify_item(None if np.isnan(m) else m, cm, popularity_threshold(config.popularity_factor, int(nn)),
                                 None if np.isnan(a) else a)
                   for m, cm, nn, a in zip(df["mix"], df["cm"], n, df["cm_avg"])]
    df["action"] = df["class"].map(ACTIONS)

    sugg = [suggest_price(r.price, r.plate_cost, r.units, config.target_food_cost, config.max_increase, config.round_to, k)
            for r in df.itertuples()]
    df["suggested_price"] = [s.suggested_price if s else np.nan for s in sugg]
    df["suggested_food_cost_pct"] = [s.suggested_food_cost_pct if s else np.nan for s in sugg]
    df["reaches_target"] = pd.array([s.reaches_target if s else None for s in sugg], dtype="boolean")
    df["static_profit_uplift"] = [s.static_profit_uplift if s else np.nan for s in sugg]
    for r in df[df["reaches_target"] == False].itertuples():  # noqa: E712
        warnings.append(f"{r.item_id}: still above target after the capped increase; rework recipe or reconsider the dish")
    for i in df.index[df["units"] == 0]:
        warnings.append(f"{df.at[i, 'item_id']}: no sales in the window")

    df = df.sort_values(["gross_profit", "item_id"], ascending=[False, True]).reset_index(drop=True)
    return MenuResult(df, config, start.date(), counts, sorted(warnings))
