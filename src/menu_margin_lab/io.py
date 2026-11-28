"""CSV loaders: parse, normalise and validate input files."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from menu_margin_lab.validation import (
    DataError, duplicates, non_empty_ids, numeric, require_columns, row_no,
)

UNITS = ("g", "ml", "each")


def _read(path: str | Path, label: str) -> pd.DataFrame:
    p = Path(path)
    if not p.is_file():
        raise DataError([f"{label}: file not found: {p}"])
    try:
        df = pd.read_csv(p, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except pd.errors.EmptyDataError:
        raise DataError([f"{label}: file is empty"]) from None
    df.columns = [str(c).strip() for c in df.columns]
    for c in df.columns:
        df[c] = df[c].str.strip()
    return df


def _raise(problems: list[str]) -> None:
    if problems:
        raise DataError(problems)


def load_menu(path: str | Path) -> pd.DataFrame:
    """Load menu.csv into item_id, name, category, price, plate_cost (NaN if blank)."""
    df = _read(path, "menu")
    require_columns(df, ["item_id", "name", "price"], "menu")
    problems: list[str] = []
    non_empty_ids(df, "item_id", "menu", problems)
    duplicates(df[df["item_id"] != ""], "item_id", "menu", problems)
    df["price"] = numeric(df, "price", "menu", problems)
    for i in df.index[df["price"] <= 0]:
        problems.append(f"menu row {row_no(int(i))}: 'price' must be > 0")
    if "plate_cost" not in df.columns:
        df["plate_cost"] = ""
    df["plate_cost"] = numeric(df, "plate_cost", "menu", problems, optional=True)
    for i in df.index[df["plate_cost"] < 0]:
        problems.append(f"menu row {row_no(int(i))}: 'plate_cost' must be >= 0")
    if "category" not in df.columns:
        df["category"] = ""
    df["category"] = df["category"].replace("", "Uncategorized")
    _raise(problems)
    return df[["item_id", "name", "category", "price", "plate_cost"]].reset_index(drop=True)


def load_sales(path: str | Path) -> pd.DataFrame:
    """Load sales.csv into date (datetime64, date only), item_id, quantity."""
    df = _read(path, "sales")
    require_columns(df, ["date", "item_id", "quantity"], "sales")
    problems: list[str] = []
    df["quantity"] = numeric(df, "quantity", "sales", problems)
    for i in df.index[df["quantity"] < 0]:
        problems.append(f"sales row {row_no(int(i))}: 'quantity' must be >= 0")
    dates = pd.to_datetime(df["date"].str.slice(0, 10), format="%Y-%m-%d", errors="coerce")
    for i in df.index[dates.isna()]:
        problems.append(f"sales row {row_no(int(i))}: unparsable date '{df.at[i, 'date']}'")
    _raise(problems)
    df["date"] = dates
    return df[["date", "item_id", "quantity"]].reset_index(drop=True)


def load_ingredients(path: str | Path) -> pd.DataFrame:
    """Load ingredients.csv; yield_pct defaults to 1.0."""
    df = _read(path, "ingredients")
    require_columns(df, ["ingredient_id", "name", "base_unit", "pack_cost", "pack_qty"], "ingredients")
    problems: list[str] = []
    non_empty_ids(df, "ingredient_id", "ingredients", problems)
    duplicates(df[df["ingredient_id"] != ""], "ingredient_id", "ingredients", problems)
    for i in df.index[~df["base_unit"].isin(UNITS)]:
        problems.append(f"ingredients row {row_no(int(i))}: base_unit '{df.at[i, 'base_unit']}' not in g, ml, each")
    df["pack_cost"] = numeric(df, "pack_cost", "ingredients", problems)
    for i in df.index[df["pack_cost"] < 0]:
        problems.append(f"ingredients row {row_no(int(i))}: 'pack_cost' must be >= 0")
    df["pack_qty"] = numeric(df, "pack_qty", "ingredients", problems)
    for i in df.index[df["pack_qty"] <= 0]:
        problems.append(f"ingredients row {row_no(int(i))}: 'pack_qty' must be > 0")
    if "yield_pct" not in df.columns:
        df["yield_pct"] = ""
    df["yield_pct"] = numeric(df, "yield_pct", "ingredients", problems, optional=True).fillna(1.0)
    for i in df.index[(df["yield_pct"] <= 0) | (df["yield_pct"] > 1)]:
        problems.append(f"ingredients row {row_no(int(i))}: 'yield_pct' must be in (0, 1]")
    _raise(problems)
    return df[["ingredient_id", "name", "base_unit", "pack_cost", "pack_qty", "yield_pct"]].reset_index(drop=True)


def load_recipes(path: str | Path) -> pd.DataFrame:
    """Load recipes.csv into item_id, ingredient_id, quantity."""
    df = _read(path, "recipes")
    require_columns(df, ["item_id", "ingredient_id", "quantity"], "recipes")
    problems: list[str] = []
    df["quantity"] = numeric(df, "quantity", "recipes", problems)
    for i in df.index[df["quantity"] <= 0]:
        problems.append(f"recipes row {row_no(int(i))}: 'quantity' must be > 0")
    _raise(problems)
    return df[["item_id", "ingredient_id", "quantity"]].reset_index(drop=True)


def cross_check(menu: pd.DataFrame, sales: pd.DataFrame | None = None,
                ingredients: pd.DataFrame | None = None,
                recipes: pd.DataFrame | None = None) -> tuple[list[str], list[str]]:
    """Check relations between files; return (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    recipe_items: set[str] = set()
    if recipes is not None:
        known = set(ingredients["ingredient_id"]) if ingredients is not None else set()
        for i in recipes.index[~recipes["ingredient_id"].isin(known)]:
            errors.append(f"recipes row {row_no(int(i))}: unknown ingredient_id '{recipes.at[i, 'ingredient_id']}'")
        recipe_items = set(recipes["item_id"])
        extra = sorted(recipe_items - set(menu["item_id"]))
        if extra:
            warnings.append(f"recipes for items not on the menu were ignored: {', '.join(extra)}")
    for i in menu.index[menu["plate_cost"].isna() & ~menu["item_id"].isin(recipe_items)]:
        errors.append(f"menu row {row_no(int(i))}: item '{menu.at[i, 'item_id']}' has neither plate_cost nor a recipe")
    if sales is not None:
        unknown = sales.loc[~sales["item_id"].isin(set(menu["item_id"])), "item_id"]
        if len(unknown):
            warnings.append(f"{len(unknown)} sales row(s) for unknown items were ignored: {', '.join(sorted(set(unknown)))}")
    return errors, warnings
