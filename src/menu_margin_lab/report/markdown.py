"""Markdown report rendering."""
from __future__ import annotations

from typing import Any

import pandas as pd

from menu_margin_lab.models import MenuResult


def money(x: Any) -> str:
    """Two-decimal number with thousands separator; n/a when undefined."""
    return "n/a" if x is None or pd.isna(x) else f"{x:,.2f}"


def pct(x: Any) -> str:
    """Percentage with one decimal; n/a when undefined."""
    return "n/a" if x is None or pd.isna(x) else f"{x * 100:.1f}%"


def _cell(x: Any) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ")


def table(headers: list[str], rows: list[list[Any]]) -> str:
    """Render a Markdown table with escaped cells."""
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(" --- " for _ in headers) + "|"]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def render_analysis(result: MenuResult) -> str:
    """Render the full analysis report."""
    c, k = result.config, result.kpis()
    first_day = (pd.Timestamp(result.window_start) + pd.Timedelta(days=1)).date()
    n = result.row_counts
    parts = ["# Menu margin report", "", "## Overview", "",
             f"- As of: {c.as_of}",
             f"- Sales window: {first_day} to {c.as_of} ({c.lookback_days} days)",
             f"- Sales rows used: {n['in_window']}; before window: {n['before_window']}; "
             f"after as_of: {n['after_as_of']}; unknown items: {n['unknown_items']}",
             f"- Scope: {c.scope}; popularity factor {c.popularity_factor}; target food cost {pct(c.target_food_cost)}; "
             f"max increase {pct(c.max_increase)}; round to {c.round_to}",
             f"- Tax rate: {pct(c.tax_rate)}; prices include tax: {'yes' if c.prices_include_tax else 'no'}"]
    if result.warnings:
        parts += ["", "### Warnings", ""] + [f"- {w}" for w in result.warnings]
    parts += ["", "## Key figures", "", table(["Measure", "Value"], [
        ["Units sold", f"{k['total_units']:,.0f}"], ["Net revenue", money(k["net_revenue"])],
        ["Plate cost total", money(k["plate_cost_total"])], ["Gross profit", money(k["gross_profit"])],
        ["Gross margin", pct(k["gross_margin"])], ["Food cost %", pct(k["overall_food_cost_pct"])],
        ["Average contribution margin", money(k["cm_avg"])], ["Items without sales", k["items_without_sales"]]])]
    tva = k["theoretical_vs_actual"]
    if tva:
        parts += ["", "## Theoretical vs actual", "", table(["Measure", "Value"], [
            ["Theoretical cost", money(k["plate_cost_total"])], ["Actual cost", money(tva["actual_cost"])],
            ["Variance", money(tva["variance"])], ["Variance %", pct(tva["variance_pct"])],
            ["Actual food cost %", pct(tva["actual_food_cost_pct"])]])]
    cl = result.classes()
    parts += ["", "## Menu-engineering classes", "", table(
        ["Class", "Items", "Units share", "Revenue share", "Gross profit share", "Recommended action"],
        [[i, int(r["items"]), pct(r["share_units"]), pct(r["share_revenue"]), pct(r["share_gross_profit"]), r["action"]]
         for i, r in cl.iterrows()])]
    cat = result.categories()
    parts += ["", "## Categories", "", table(
        ["Category", "Items", "Units", "Revenue", "Gross profit", "Food cost %"],
        [[i, int(r["items"]), f"{r['units']:,.0f}", money(r["revenue"]), money(r["gross_profit"]), pct(r["food_cost_pct"])]
         for i, r in cat.iterrows()])]
    parts += ["", "## Items by gross profit", "", table(
        ["Item", "Category", "Price", "Plate cost", "Food cost %", "CM", "Units", "Revenue", "Gross profit", "Class"],
        [[r["name"], r["category"], money(r["price"]), money(r["plate_cost"]), pct(r["food_cost_pct"]), money(r["cm"]),
          f"{r['units']:,.0f}", money(r["revenue"]), money(r["gross_profit"]), r["class"]]
         for _, r in result.items.iterrows()])]
    sg = result.price_suggestions()
    parts += ["", "## Price suggestions", ""]
    if sg.empty:
        parts.append("No item is above the target food cost.")
    else:
        parts += [table(
            ["Item", "Current", "Suggested", "Food cost % now", "Food cost % after", "Reaches target",
             "Static profit uplift (before demand response)"],
            [[r["name"], money(r["price"]), money(r["suggested_price"]), pct(r["food_cost_pct"]),
              pct(r["suggested_food_cost_pct"]), "yes" if r["reaches_target"] else "no: rework recipe or reconsider the dish",
              money(r["static_profit_uplift"])] for _, r in sg.iterrows()]),
            "", "A suggested price can exceed the capped increase by less than one rounding step."]
    return "\n".join(parts) + "\n"


def render_reprice(sim: dict[str, Any]) -> str:
    """Render a repricing simulation as Markdown."""
    t = sim["totals"]
    out = ["# Repricing simulation", "", f"Assumed price elasticity: {sim['elasticity']} (an assumption, not measured).",
           sim["notice"], "", "## Totals", "", table(["Measure", "Before", "After", "Delta"], [
               ["Units", f"{t['units']['before']:,.1f}", f"{t['units']['after']:,.1f}", f"{t['units']['delta']:+,.1f}"],
               ["Net revenue", money(t["revenue"]["before"]), money(t["revenue"]["after"]), f"{t['revenue']['delta']:+,.2f}"],
               ["Gross profit", money(t["gross_profit"]["before"]), money(t["gross_profit"]["after"]),
                f"{t['gross_profit']['delta']:+,.2f}"],
               ["Food cost %", pct(t["food_cost_pct"]["before"]), pct(t["food_cost_pct"]["after"]), ""]]),
           "", "## Items", "", table(
               ["Item", "Price before", "Price after", "Units before", "Units after", "Gross profit before",
                "Gross profit after", "Delta"],
               [[r["name"], money(r["price_before"]), money(r["price_after"]), f"{r['units_before']:,.1f}",
                 f"{r['units_after']:,.1f}", money(r["gross_profit_before"]), money(r["gross_profit_after"]),
                 f"{r['gross_profit_delta']:+,.2f}"] for _, r in sim["items"].iterrows()])]
    return "\n".join(out) + "\n"


def render_cost(items: pd.DataFrame, lines: pd.DataFrame) -> str:
    """Render plate costs and the ingredient breakdown as Markdown."""
    has_menu = "price" in items.columns
    headers = ["Item", "Plate cost"] + (["Price", "Food cost %", "CM"] if has_menu else [])
    rows = []
    for _, r in items.iterrows():
        label = r["name"] if has_menu and isinstance(r.get("name"), str) else r["item_id"]
        row = [label, f"{r['plate_cost']:.4f}"]
        if has_menu:
            row += [money(r["price"]), pct(r["food_cost_pct"]), money(r["cm"])]
        rows.append(row)
    out = ["# Plate costs", "", table(headers, rows), "", "## Ingredient breakdown", "", table(
        ["Item", "Ingredient", "Quantity", "Unit", "Usable unit cost", "Line cost"],
        [[r["item_id"], r["ingredient"], f"{r['quantity']:g}", r["base_unit"], f"{r['unit_cost']:.4f}",
          f"{r['line_cost']:.4f}"] for _, r in lines.iterrows()])]
    return "\n".join(out) + "\n"
