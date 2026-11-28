from datetime import date

import pandas as pd
import pytest

from menu_margin_lab.analysis import analyze
from menu_margin_lab.config import Config
from menu_margin_lab.costing import plate_costs
from menu_margin_lab.validation import DataError

D = pd.Timestamp("2026-06-30")


def menu(rows):
    df = pd.DataFrame(rows, columns=["item_id", "name", "category", "price", "plate_cost"])
    df["plate_cost"] = df["plate_cost"].astype(float)
    return df


def sales(rows):
    return pd.DataFrame([(pd.Timestamp(d), i, q) for d, i, q in rows], columns=["date", "item_id", "quantity"])


# Example 1: A 12/3 q100, B 10/5 q300, C 20/6 q40, D 8/6 q60
M1 = menu([("A", "A", "Mains", 12, 3), ("B", "B", "Mains", 10, 5), ("C", "C", "Desserts", 20, 6), ("D", "D", "Desserts", 8, 6)])
S1 = sales([(D, "A", 100), (D, "B", 300), (D, "C", 40), (D, "D", 60)])


def cls(r):
    return dict(zip(r.items["item_id"], r.items["class"]))


def test_example1_menu_scope():
    r = analyze(M1, S1)
    assert cls(r) == {"A": "STAR", "B": "PLOWHORSE", "C": "PUZZLE", "D": "DOG"}
    k = r.kpis()
    assert k["net_revenue"] == pytest.approx(5480)       # 1200+3000+800+480
    assert k["plate_cost_total"] == pytest.approx(2400)  # 300+1500+240+360
    assert k["gross_profit"] == pytest.approx(3080)
    assert k["overall_food_cost_pct"] == pytest.approx(2400 / 5480)
    assert k["gross_margin"] == pytest.approx(3080 / 5480)
    assert k["cm_avg"] == pytest.approx(6.16)
    assert r.config.as_of == date(2026, 6, 30)


def test_example2_category_scope():
    r = analyze(M1, S1, config=Config(scope="category"))
    assert cls(r) == {"A": "PUZZLE", "B": "PLOWHORSE", "C": "STAR", "D": "PLOWHORSE"}
    it = r.items.set_index("item_id")
    assert it.loc["A", "cm_avg"] == pytest.approx(6.0) and it.loc["C", "cm_avg"] == pytest.approx(6.8)
    assert it.loc["A", "threshold"] == pytest.approx(0.35)


def test_example3_suggestions_and_ordering():
    s = analyze(M1, S1).price_suggestions().set_index("item_id")
    assert list(s.index) == ["B", "D"]
    assert s.loc["B", "suggested_price"] == 11.5 and s.loc["B", "static_profit_uplift"] == pytest.approx(450)
    assert s.loc["D", "suggested_price"] == 9.2 and s.loc["D", "static_profit_uplift"] == pytest.approx(72)
    assert not s["reaches_target"].any()


def test_example5_variance():
    k = analyze(M1, S1, config=Config(actual_cost=2700)).kpis()["theoretical_vs_actual"]
    assert k["variance"] == pytest.approx(300) and k["variance_pct"] == pytest.approx(0.125)
    assert k["actual_food_cost_pct"] == pytest.approx(2700 / 5480)
    assert analyze(M1, S1).kpis()["theoretical_vs_actual"] is None


def test_example4_recipe_costing_and_override():
    ing = pd.DataFrame([("ch", "Chicken", "g", 24.0, 5000.0, 0.8), ("oil", "Oil", "ml", 9.0, 1000.0, 1.0),
                        ("bun", "Bun", "each", 6.0, 12.0, 1.0)],
                       columns=["ingredient_id", "name", "base_unit", "pack_cost", "pack_qty", "yield_pct"])
    rec = pd.DataFrame([("X", "ch", 200.0), ("X", "oil", 15.0), ("X", "bun", 1.0)],
                       columns=["item_id", "ingredient_id", "quantity"])
    assert plate_costs(ing, rec)["X"] == pytest.approx(1.835)
    m = menu([("X", "Burger", "Mains", 9.5, None)])
    r = analyze(m, sales([(D, "X", 10)]), ing, rec)
    row = r.items.iloc[0]
    assert row["plate_cost"] == pytest.approx(1.835) and row["cost_source"] == "recipe"
    assert row["food_cost_pct"] == pytest.approx(1.835 / 9.5) and row["cm"] == pytest.approx(7.665)
    m2 = menu([("X", "Burger", "Mains", 9.5, 1.0)])
    r2 = analyze(m2, sales([(D, "X", 10)]), ing, rec)
    assert r2.items.iloc[0]["plate_cost"] == 1.0 and any("differs from recipe cost" in w for w in r2.warnings)
    m3 = menu([("X", "Burger", "Mains", 9.5, 1.8)])
    assert not any("differs" in w for w in analyze(m3, sales([(D, "X", 10)]), ing, rec).warnings)


def test_example6_tax():
    m = menu([("T", "T", "x", 9.6, 3.0)])
    c = Config(tax_rate=0.2, prices_include_tax=True)
    r = analyze(m, sales([(D, "T", 5)]), config=c)
    row = r.items.iloc[0]
    assert row["net_price"] == pytest.approx(8.0) and row["food_cost_pct"] == pytest.approx(0.375)
    assert row["suggested_price"] == 11.05
    m12 = menu([("T", "T", "x", 12.0, 3.0)])
    r12 = analyze(m12, sales([(D, "T", 1)]), config=c).items.iloc[0]
    assert r12["cm"] == pytest.approx(7.0) and r12["food_cost_pct"] == pytest.approx(0.30)
    assert any("prices_include_tax" in w for w in analyze(M1, S1, config=Config(tax_rate=0.2)).warnings)


def test_example7_reprice():
    r = analyze(M1, S1).reprice({"B": 11.5})
    t = r["items"].set_index("item_id")
    assert t.loc["B", "units_after"] == pytest.approx(253.68, abs=0.05)
    assert t.loc["B", "gross_profit_delta"] == pytest.approx(148.9, abs=0.1)
    assert t.loc["A", "gross_profit_delta"] == 0
    assert r["totals"]["gross_profit"]["delta"] == pytest.approx(148.9, abs=0.1)
    assert "not a forecast" in r["notice"]
    z = analyze(M1, S1).reprice({"B": 11.5}, elasticity=0)
    assert z["totals"]["units"]["delta"] == 0
    same = analyze(M1, S1).reprice({})
    assert same["totals"]["gross_profit"]["delta"] == 0 and same["totals"]["food_cost_pct"]["after"] == pytest.approx(2400 / 5480)
    with pytest.raises(DataError, match="must be <= 0"):
        analyze(M1, S1).reprice({}, elasticity=0.5)
    with pytest.raises(DataError, match="unknown item_id 'Z'"):
        analyze(M1, S1).reprice({"Z": 5})


def test_window_rules_and_summing():
    rows = [(D, "A", 60), (D, "A", 40), (D - pd.Timedelta(days=89), "A", 5), (D - pd.Timedelta(days=90), "A", 1000),
            (D + pd.Timedelta(days=1), "A", 7), (D, "Q", 3)]
    m = menu([("A", "A", "x", 12, 3)])
    r = analyze(m, sales(rows), config=Config(as_of=D.date()))
    assert r.items.iloc[0]["units"] == 105           # 60+40 same day, +5 on day 89 (inclusive), 90 days back excluded
    assert r.row_counts == {"in_window": 3, "before_window": 1, "after_as_of": 1, "unknown_items": 1}
    assert any("unknown items" in w and "Q" in w for w in r.warnings)
    assert any("Only 2 day(s)" in w for w in r.warnings)


def test_zero_sales_counts_in_n_and_no_data():
    m = menu([("A", "A", "x", 12, 3), ("B", "B", "x", 10, 5)])
    r = analyze(m, sales([(D, "A", 10)]))
    assert r.items.set_index("item_id").loc["A", "threshold"] == pytest.approx(0.35)  # 0.7 / N=2
    assert cls(r) == {"A": "STAR", "B": "DOG"}
    none = analyze(m, sales([(D, "Z", 1)]), config=Config(as_of=D.date()))
    assert set(none.items["class"]) == {"NO DATA"} and none.kpis()["gross_margin"] is None
    assert none.kpis()["cm_avg"] is None and none.kpis()["items_without_sales"] == 2


def test_single_item_negative_cm_zero_cost():
    r = analyze(menu([("A", "A", "x", 5, 8)]), sales([(D, "A", 3)]))
    assert cls(r) == {"A": "STAR"} and any("negative margin" in w for w in r.warnings)
    z = analyze(menu([("A", "A", "x", 5, 0)]), sales([(D, "A", 3)]))
    assert any("plate cost is zero" in w for w in z.warnings) and z.price_suggestions().empty


def test_errors_and_determinism():
    with pytest.raises(DataError, match="neither plate_cost nor a recipe"):
        analyze(menu([("A", "A", "x", 5, None)]), sales([(D, "A", 1)]))
    ing = pd.DataFrame([("c", "c", "g", 1.0, 1.0, 1.0)], columns=["ingredient_id", "name", "base_unit", "pack_cost", "pack_qty", "yield_pct"])
    rec = pd.DataFrame([("A", "ghost", 1.0)], columns=["item_id", "ingredient_id", "quantity"])
    with pytest.raises(DataError, match="row 2: unknown ingredient_id 'ghost'"):
        analyze(menu([("A", "A", "x", 5, None)]), sales([(D, "A", 1)]), ing, rec)
    with pytest.raises(DataError, match="popularity_factor"):
        Config(popularity_factor=0)
    with pytest.raises(DataError, match="scope"):
        Config(scope="x")
    a = analyze(M1, S1).to_dict()
    b = analyze(M1.sample(frac=1, random_state=1), S1.sample(frac=1, random_state=2)).to_dict()
    assert a == b


def test_tables_and_json_clean():
    import json
    r = analyze(M1, S1, config=Config(actual_cost=2700))
    c = r.classes()
    assert list(c.index) == ["STAR", "PLOWHORSE", "PUZZLE", "DOG"]
    assert c["items"].sum() == 4 and c["gross_profit"].sum() == pytest.approx(3080)
    assert c["share_gross_profit"].sum() == pytest.approx(1.0)
    cat = r.categories()
    assert cat.loc["Mains", "gross_profit"] == pytest.approx(2400) and cat.loc["Desserts", "food_cost_pct"] == pytest.approx(600 / 1280)
    json.dumps(r.to_dict(), allow_nan=False)
    nodata = analyze(M1, sales([(D, "Z", 1)]), config=Config(as_of=D.date())).to_dict()
    json.dumps(nodata, allow_nan=False)
