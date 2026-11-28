import json

import pandas as pd

from menu_margin_lab import Config, analyze
from menu_margin_lab.costing import cost_breakdown
from menu_margin_lab.report.markdown import render_analysis


def test_empty_suggestions_and_nodata_markdown():
    m = pd.DataFrame([("A", "Soup", "x", 10.0, 2.0)], columns=["item_id", "name", "category", "price", "plate_cost"])
    s = pd.DataFrame([(pd.Timestamp("2026-01-01"), "Z", 1.0)], columns=["date", "item_id", "quantity"])
    r = analyze(m, s, config=Config(as_of=pd.Timestamp("2026-01-01").date()))
    md = render_analysis(r)
    assert "No item is above the target food cost." in md and "NO DATA" in md and "n/a" in md
    json.loads(r.to_json())


def test_cost_breakdown_example4():
    ing = pd.DataFrame([("ch", "Chicken", "g", 24.0, 5000.0, 0.8), ("oil", "Oil", "ml", 9.0, 1000.0, 1.0),
                        ("bun", "Bun", "each", 6.0, 12.0, 1.0)],
                       columns=["ingredient_id", "name", "base_unit", "pack_cost", "pack_qty", "yield_pct"])
    rec = pd.DataFrame([("X", "ch", 200.0), ("X", "oil", 15.0), ("X", "bun", 1.0)], columns=["item_id", "ingredient_id", "quantity"])
    items, lines = cost_breakdown(ing, rec)
    assert abs(items.loc[0, "plate_cost"] - 1.835) < 1e-9
    assert [round(x, 3) for x in lines["line_cost"]] == [1.2, 0.135, 0.5]
