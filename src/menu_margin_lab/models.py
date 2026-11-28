"""Result container returned by analyze()."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from menu_margin_lab.classification import ACTIONS
from menu_margin_lab.config import Config
from menu_margin_lab.scenarios import reprice_item, variance
from menu_margin_lab.validation import DataError, check_config

CLASS_ORDER = ["STAR", "PLOWHORSE", "PUZZLE", "DOG", "NO DATA"]
SUGGESTION_COLS = ["suggested_price", "suggested_food_cost_pct", "reaches_target", "static_profit_uplift"]
ITEM_CSV_COLUMNS = [
    "item_id", "name", "category", "price", "net_price", "plate_cost", "cost_source", "cm", "food_cost_pct",
    "units", "revenue", "cost", "gross_profit", "mix", "threshold", "cm_avg", "class", *SUGGESTION_COLS]


def _div(a: float, b: float) -> float | None:
    return None if b == 0 else float(a / b)


def plain(value: Any) -> Any:
    """Convert NaN, inf and numpy scalars to plain Python values (None for NaN or inf)."""
    if isinstance(value, (np.floating, float)):
        return None if np.isnan(value) or np.isinf(value) else float(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    return None if value is pd.NA else value


def frame_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    """DataFrame rows as JSON-safe dictionaries."""
    return [{c: plain(v) for c, v in row.items()} for row in df.to_dict("records")]


@dataclass(frozen=True)
class MenuResult:
    """Outcome of an analysis.

    Attributes:
        items: One row per menu item with costs, margins, sales, class and suggestions.
        config: The configuration used (as_of resolved).
        window_start: First excluded day; the window is (window_start, as_of].
        row_counts: Sales rows in the window, before it, after as_of, and for unknown items.
        warnings: Human-readable warnings.
    """

    items: pd.DataFrame
    config: Config
    window_start: date
    row_counts: dict[str, int]
    warnings: list[str] = field(default_factory=list)

    def classes(self) -> pd.DataFrame:
        """Per-class item counts, units, revenue, gross profit and shares of the totals."""
        g = self.items.groupby("class")[["units", "revenue", "gross_profit"]].sum()
        g.insert(0, "items", self.items.groupby("class").size())
        g = g.reindex(CLASS_ORDER).dropna(subset=["items"])
        for col in ("units", "revenue", "gross_profit"):
            total = self.items[col].sum()
            g[f"share_{col}"] = g[col] / total if total else np.nan
        g["action"] = [ACTIONS[c] for c in g.index]
        return g

    def categories(self) -> pd.DataFrame:
        """Per-category totals with food cost % and gross margin (NaN where undefined)."""
        g = self.items.groupby("category")[["units", "revenue", "cost", "gross_profit"]].sum()
        g.insert(0, "items", self.items.groupby("category").size())
        rev = g["revenue"].where(g["revenue"] != 0)
        g["food_cost_pct"] = g["cost"] / rev
        g["gross_margin"] = g["gross_profit"] / rev
        return g

    def kpis(self) -> dict[str, Any]:
        """Menu-level KPIs; undefined ratios are None."""
        it = self.items
        units, rev = float(it["units"].sum()), float(it["revenue"].sum())
        cost, gp = float(it["cost"].sum()), float(it["gross_profit"].sum())
        out: dict[str, Any] = {
            "total_units": units, "net_revenue": rev, "plate_cost_total": cost,
            "gross_profit": gp, "gross_margin": _div(gp, rev),
            "overall_food_cost_pct": _div(cost, rev), "cm_avg": _div(gp, units),
            "class_counts": {c: int((it["class"] == c).sum()) for c in CLASS_ORDER},
            "items_without_sales": int((it["units"] == 0).sum()),
            "theoretical_vs_actual": None,
        }
        ac = self.config.actual_cost
        if ac is not None:
            var, pct = variance(cost, ac)
            out["theoretical_vs_actual"] = {
                "actual_cost": ac, "variance": var, "variance_pct": pct,
                "actual_food_cost_pct": _div(ac, rev)}
        return out

    def price_suggestions(self) -> pd.DataFrame:
        """Items with a price suggestion, sorted by static profit uplift (largest first)."""
        s = self.items[self.items["suggested_price"].notna()]
        cols = ["item_id", "name", "price", "plate_cost", "food_cost_pct", *SUGGESTION_COLS]
        return s.sort_values(["static_profit_uplift", "item_id"], ascending=[False, True])[cols].reset_index(drop=True)

    def reprice(self, new_prices: dict[str, float], elasticity: float | None = None) -> dict[str, Any]:
        """Simulate new displayed prices with constant-elasticity demand.

        This is an assumption-driven estimate, not a forecast. Items missing from
        new_prices keep their price.

        Args:
            new_prices: Mapping of item_id to new displayed price.
            elasticity: Overrides the configured elasticity (must be <= 0).

        Returns:
            Dict with "items" (per-item before/after/delta DataFrame), "totals", "elasticity"
            and "notice".
        """
        e = self.config.elasticity if elasticity is None else elasticity
        problems = check_config(elasticity=e)
        it = self.items.set_index("item_id")
        unknown = sorted(set(new_prices) - set(it.index))
        problems += [f"reprice: unknown item_id '{u}'" for u in unknown]
        problems += [f"reprice: price for '{k}' must be > 0" for k, v in new_prices.items() if v <= 0]
        if problems:
            raise DataError(problems)
        k = self.config.k
        rows = []
        for item_id, r in it.iterrows():
            p2 = float(new_prices.get(str(item_id), r["price"]))
            a = reprice_item(r["units"], r["price"], p2, r["plate_cost"], e, k)
            rows.append({
                "item_id": item_id, "name": r["name"], "price_before": r["price"], "price_after": p2,
                "units_before": r["units"], "units_after": a["units"],
                "revenue_before": r["revenue"], "revenue_after": a["revenue"],
                "gross_profit_before": r["gross_profit"], "gross_profit_after": a["gross_profit"]})
        df = pd.DataFrame(rows)
        for m in ("units", "revenue", "gross_profit"):
            df[f"{m}_delta"] = df[f"{m}_after"] - df[f"{m}_before"]
        cost_b, cost_a = float(it["cost"].sum()), float((df["units_after"].to_numpy() * it["plate_cost"].to_numpy()).sum())
        totals: dict[str, Any] = {}
        for m in ("units", "revenue", "gross_profit"):
            b, a = float(df[f"{m}_before"].sum()), float(df[f"{m}_after"].sum())
            totals[m] = {"before": b, "after": a, "delta": a - b}
        rb, ra = totals["revenue"]["before"], totals["revenue"]["after"]
        totals["food_cost_pct"] = {"before": _div(cost_b, rb), "after": _div(cost_a, ra)}
        return {"items": df, "totals": totals, "elasticity": e,
                "notice": "Estimate based on an assumed constant price elasticity; not a forecast."}

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dictionary with NaN replaced by None."""
        return {
            "as_of": self.config.as_of.isoformat() if self.config.as_of else None,
            "window_start_exclusive": self.window_start.isoformat(),
            "row_counts": self.row_counts, "warnings": self.warnings,
            "kpis": self.kpis(), "items": frame_records(self.items)}

    def to_json(self) -> str:
        """Full report as indented JSON (no NaN or inf)."""
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False, allow_nan=False) + "\n"

    def to_csv(self) -> str:
        """Per-item table as CSV (blank cells where a value is undefined)."""
        return self.items[ITEM_CSV_COLUMNS].to_csv(index=False, lineterminator="\n")

    def to_markdown(self) -> str:
        """Full report as Markdown."""
        from menu_margin_lab.report.markdown import render_analysis

        return render_analysis(self)
