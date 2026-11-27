import pytest
from menu_margin_lab.costing import unit_cost_usable, plate_cost, net_price, food_cost_pct
from menu_margin_lab.classification import popularity_threshold, weighted_cm, classify_item
from menu_margin_lab.pricing import suggest_price, ceil_to_step
from menu_margin_lab.scenarios import reprice_item, variance

def test_example4():
    assert unit_cost_usable(24, 5000, 0.8) == pytest.approx(0.006)
    c = plate_cost([(200, 0.006), (15, 0.009), (1, 0.5)])
    assert c == pytest.approx(1.835)
    assert food_cost_pct(c, 9.5) == pytest.approx(0.19316, abs=1e-5)

def test_example1_and_2():
    items = {"A": (100, 9), "B": (300, 5), "C": (40, 14), "D": (60, 2)}
    u = [v[0] for v in items.values()]; cm = [v[1] for v in items.values()]
    avg = weighted_cm(u, cm); assert avg == pytest.approx(6.16)
    th = popularity_threshold(0.7, 4); assert th == pytest.approx(0.175)
    got = [classify_item(q / 500, c, th, avg) for q, c in zip(u, cm)]
    assert got == ["STAR", "PLOWHORSE", "PUZZLE", "DOG"]
    m = weighted_cm([100, 300], [9, 5]); assert m == 6.0
    assert classify_item(.25, 9, .35, m) == "PUZZLE"
    assert classify_item(.4, 14, .35, 6.8) == "STAR"

def test_edges():
    assert classify_item(None, 1, .1, None) == "NO DATA"
    assert classify_item(.175, 6.16, .175, 6.16) == "STAR"
    assert classify_item(1.0, 5, .7, 5) == "STAR"

def test_example3():
    assert suggest_price(12, 3, 100) is None
    assert suggest_price(20, 6, 40) is None
    b = suggest_price(10, 5, 300)
    assert b.suggested_price == 11.5 and not b.reaches_target
    assert b.suggested_food_cost_pct == pytest.approx(5 / 11.5)
    assert b.static_profit_uplift == pytest.approx(450)
    d = suggest_price(8, 6, 60)
    assert d.suggested_price == 9.2 and d.static_profit_uplift == pytest.approx(72)

def test_example6_tax_and_guard():
    assert net_price(12, .2, True) == pytest.approx(10)
    s = suggest_price(9.6, 3, 1, k=1.2)
    assert s.suggested_price == 11.05
    assert ceil_to_step(9.2, .05) == 9.2 and ceil_to_step(11.5, .05) == 11.5

def test_example5_7():
    assert variance(2400, 2700) == (300, 0.125)
    assert variance(0, 5) == (5, None)
    r = reprice_item(300, 10, 11.5, 5)
    assert r["units"] == pytest.approx(253.68, abs=0.05)
    assert r["gross_profit"] - 1500 == pytest.approx(148.9, abs=0.1)
    assert reprice_item(300, 10, 11.5, 5, 0)["units"] == 300
    assert reprice_item(300, 10, 10, 5)["gross_profit"] == 1500
