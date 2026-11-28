import pandas as pd
import pytest
from menu_margin_lab.io import cross_check, load_ingredients, load_menu, load_recipes, load_sales
from menu_margin_lab.validation import DataError, check_config


def w(tmp_path, text, name="f.csv"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_menu_ok_defaults_and_blank_cost(tmp_path):
    m = load_menu(w(tmp_path, "item_id,name,price,plate_cost\nA,Soup,12,3\nB,Caf\u00e9 cr\u00e8me,10,\n"))
    assert list(m["category"]) == ["Uncategorized"] * 2
    assert m.loc[0, "plate_cost"] == 3 and pd.isna(m.loc[1, "plate_cost"])
    assert m.loc[1, "name"] == "Caf\u00e9 cr\u00e8me"


def test_menu_errors_have_row_numbers(tmp_path):
    p = w(tmp_path, "item_id,name,price,plate_cost\nA,x,0,1\nA,y,5,-2\n,z,abc,\n")
    with pytest.raises(DataError) as e:
        load_menu(p)
    msg = str(e.value)
    for frag in ["row 2: 'price' must be > 0", "row 3: duplicate item_id", "row 3: 'plate_cost' must be >= 0",
                 "row 4: 'item_id' is empty", "row 4: 'price' is not a number"]:
        assert frag in msg


def test_missing_column_empty_and_missing_file(tmp_path):
    with pytest.raises(DataError, match="missing required column"):
        load_menu(w(tmp_path, "item_id,name\nA,x\n"))
    with pytest.raises(DataError, match="no data rows"):
        load_menu(w(tmp_path, "item_id,name,price\n"))
    with pytest.raises(DataError, match="file is empty"):
        load_menu(w(tmp_path, ""))
    with pytest.raises(DataError, match="not found"):
        load_menu(tmp_path / "nope.csv")


def test_sales_datetimes_truncated_and_errors(tmp_path):
    s = load_sales(w(tmp_path, "date,item_id,quantity\n2026-01-05T13:45:00,A,2\n2026-01-05,A,3\n"))
    assert list(s["date"]) == [pd.Timestamp("2026-01-05")] * 2
    with pytest.raises(DataError) as e:
        load_sales(w(tmp_path, "date,item_id,quantity\nnot-a-date,A,1\n2026-01-01,A,-1\n2026-01-01,A,x\n"))
    msg = str(e.value)
    assert "row 2: unparsable date" in msg and "row 3: 'quantity' must be >= 0" in msg and "row 4: 'quantity' is not a number" in msg


def test_ingredients(tmp_path):
    i = load_ingredients(w(tmp_path, "ingredient_id,name,base_unit,pack_cost,pack_qty,yield_pct\nc,Chicken,g,24,5000,0.8\no,Oil,ml,9,1000,\n"))
    assert list(i["yield_pct"]) == [0.8, 1.0]
    bad = "ingredient_id,name,base_unit,pack_cost,pack_qty,yield_pct\nc,x,kg,1,1,1\nc,y,g,1,0,1.5\n"
    with pytest.raises(DataError) as e:
        load_ingredients(w(tmp_path, bad))
    msg = str(e.value)
    for frag in ["row 2: base_unit 'kg'", "row 3: duplicate ingredient_id", "row 3: 'pack_qty' must be > 0", "row 3: 'yield_pct' must be in (0, 1]"]:
        assert frag in msg


def test_ingredients_no_yield_column_defaults(tmp_path):
    i = load_ingredients(w(tmp_path, "ingredient_id,name,base_unit,pack_cost,pack_qty\nb,Bun,each,6,12\n"))
    assert i.loc[0, "yield_pct"] == 1.0


def test_recipes_and_cross_check(tmp_path):
    r = load_recipes(w(tmp_path, "item_id,ingredient_id,quantity\nA,c,200\nZ,c,1\nA,ghost,1\n"))
    with pytest.raises(DataError, match="'quantity' must be > 0"):
        load_recipes(w(tmp_path, "item_id,ingredient_id,quantity\nA,c,0\n"))
    m = load_menu(w(tmp_path, "item_id,name,price,plate_cost\nA,x,5,\nB,y,5,\nC,z,5,1\n"))
    ing = load_ingredients(w(tmp_path, "ingredient_id,name,base_unit,pack_cost,pack_qty\nc,Chicken,g,24,5000\n"))
    s = load_sales(w(tmp_path, "date,item_id,quantity\n2026-01-01,Q,1\n"))
    errors, warnings = cross_check(m, s, ing, r)
    assert any("row 4" in e and "unknown ingredient_id 'ghost'" in e for e in errors)
    assert any("menu row 3" in e and "'B'" in e for e in errors)
    assert any("not on the menu" in x and "Z" in x for x in warnings)
    assert any("unknown items" in x and "Q" in x for x in warnings)


def test_check_config():
    assert check_config(popularity_factor=0.7, target_food_cost=0.3, elasticity=-1.2) == []
    out = check_config(popularity_factor=0, target_food_cost=1, max_increase=-1, round_to=0, tax_rate=-1, elasticity=1)
    assert len(out) == 6 and "must be in (0, 1]" in out[0]
