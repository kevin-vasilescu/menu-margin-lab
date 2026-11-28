import json

import pytest
from typer.testing import CliRunner

from menu_margin_lab.cli import app

runner = CliRunner()

MENU = "item_id,name,category,price,plate_cost\nA,Alpha,Mains,12,3\nB,Beta | Pipe,Mains,10,5\nC,Caf\u00e9 Charlie,Desserts,20,6\nD,Delta,Desserts,8,6\n"
SALES = "date,item_id,quantity\n2026-06-30,A,100\n2026-06-30,B,300\n2026-06-30,C,40\n2026-06-30,D,60\n"
ING = "ingredient_id,name,base_unit,pack_cost,pack_qty,yield_pct\nch,Chicken,g,24,5000,0.8\noil,Olive oil,ml,9,1000,\nbun,Bun,each,6,12,\n"
REC = "item_id,ingredient_id,quantity\nX,ch,200\nX,oil,15\nX,bun,1\n"


@pytest.fixture
def files(tmp_path):
    for name, text in (("menu.csv", MENU), ("sales.csv", SALES), ("ingredients.csv", ING), ("recipes.csv", REC)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / "menu_x.csv").write_text("item_id,name,price\nX,Burger,9.5\n", encoding="utf-8")
    return tmp_path


def run(*args):
    return runner.invoke(app, [str(a) for a in args])


def test_version_and_help():
    r = run("--version")
    assert r.exit_code == 0 and "menumargin 0.1.0" in r.output
    assert run("--help").exit_code == 0


def test_analyze_example1_json(files):
    r = run("analyze", files / "menu.csv", files / "sales.csv", "--format", "json", "--out", files / "r.json")
    assert r.exit_code == 0, r.output
    data = json.loads((files / "r.json").read_text(encoding="utf-8"))
    assert {i["item_id"]: i["class"] for i in data["items"]} == {"A": "STAR", "B": "PLOWHORSE", "C": "PUZZLE", "D": "DOG"}
    k = data["kpis"]
    assert k["net_revenue"] == pytest.approx(5480) and k["plate_cost_total"] == pytest.approx(2400)
    assert k["gross_profit"] == pytest.approx(3080)
    assert "Items to review" in r.output and "Delta [DOG]" in r.output
    assert "Top 2 price opportunities" in r.output


def test_analyze_markdown_and_csv(files):
    r = run("analyze", files / "menu.csv", files / "sales.csv", "--out", files / "r.md", "--actual-cost", 2700)
    assert r.exit_code == 0
    md = (files / "r.md").read_text(encoding="utf-8")
    for frag in ["# Menu margin report", "Theoretical vs actual", "12.5%", "49.3%", "Caf\u00e9 Charlie", "Beta \\| Pipe",
                 "Raise price modestly", "before demand response"]:
        assert frag in md
    assert "nan" not in md.lower() and "inf" not in md.lower().replace("information", "")
    r = run("analyze", files / "menu.csv", files / "sales.csv", "--format", "csv", "--out", files / "r.csv")
    assert r.exit_code == 0 and (files / "r.csv").read_text(encoding="utf-8").startswith("item_id,name,category")


def test_analyze_category_scope_and_recipes(files):
    r = run("analyze", files / "menu.csv", files / "sales.csv", "--scope", "category", "--format", "json", "--out", files / "c.json")
    data = json.loads((files / "c.json").read_text(encoding="utf-8"))
    assert {i["item_id"]: i["class"] for i in data["items"]} == {"A": "PUZZLE", "B": "PLOWHORSE", "C": "STAR", "D": "PLOWHORSE"}
    (files / "s2.csv").write_text("date,item_id,quantity\n2026-06-30,X,10\n", encoding="utf-8")
    r = run("analyze", files / "menu_x.csv", files / "s2.csv", "--ingredients", files / "ingredients.csv",
            "--recipes", files / "recipes.csv")
    assert r.exit_code == 0 and "Units sold:     10" in r.output


def test_exit_codes(files):
    assert run("analyze", files / "missing.csv", files / "sales.csv").exit_code == 1
    assert run("analyze", files / "menu.csv", files / "sales.csv", "--popularity-factor", 0).exit_code == 1
    assert run("analyze", files / "menu.csv", files / "sales.csv", "--as-of", "nope").exit_code == 2
    assert run("analyze", files / "menu.csv", files / "sales.csv", "--ingredients", files / "ingredients.csv").exit_code == 2
    assert run("analyze", files / "menu.csv", files / "sales.csv", "--format", "xlsx").exit_code == 2
    assert run("nonsense").exit_code == 2
    bad = run("analyze", files / "missing.csv", files / "sales.csv")
    assert "Traceback" not in bad.output and "error: menu: file not found" in bad.output


def test_cost_command(files):
    r = run("cost", files / "ingredients.csv", files / "recipes.csv", "--menu", files / "menu_x.csv")
    assert r.exit_code == 0 and "1.8350" in r.output and "19.3%" in r.output and "7.67" in r.output
    r = run("cost", files / "ingredients.csv", files / "recipes.csv", "--format", "json")
    data = json.loads(r.output)
    assert data["items"][0]["plate_cost"] == pytest.approx(1.835) and len(data["items"][0]["lines"]) == 3
    r = run("cost", files / "ingredients.csv", files / "recipes.csv", "--format", "csv", "--out", files / "c.csv")
    assert r.exit_code == 0 and "plate_cost" in (files / "c.csv").read_text(encoding="utf-8")


def test_reprice_command(files):
    r = run("reprice", files / "menu.csv", files / "sales.csv", "--set", "B=11.5", "--format", "json")
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["totals"]["gross_profit"]["delta"] == pytest.approx(148.9, abs=0.1)
    assert data["elasticity"] == -1.2 and data["elasticity_is_assumption"] is True
    r = run("reprice", files / "menu.csv", files / "sales.csv", "--apply-suggestions")
    assert r.exit_code == 0 and "not a forecast" in r.output and "assumption" in r.output
    r = run("reprice", files / "menu.csv", files / "sales.csv", "--set", "B=11.5", "--elasticity", 0, "--format", "json")
    assert json.loads(r.output)["totals"]["units"]["delta"] == 0
    assert run("reprice", files / "menu.csv", files / "sales.csv").exit_code == 2
    assert run("reprice", files / "menu.csv", files / "sales.csv", "--apply-suggestions", "--set", "B=1").exit_code == 2
    assert run("reprice", files / "menu.csv", files / "sales.csv", "--set", "B").exit_code == 2
    assert run("reprice", files / "menu.csv", files / "sales.csv", "--set", "Z=5").exit_code == 1
    assert run("reprice", files / "menu.csv", files / "sales.csv", "--set", "B=5", "--elasticity", 1).exit_code == 1
    assert run("reprice", files / "menu.csv", files / "sales.csv", "--set", "B=5", "--format", "csv").exit_code == 0


def test_validate_command(files):
    r = run("validate", files / "menu.csv", "--sales", files / "sales.csv")
    assert r.exit_code == 0 and "All files are valid" in r.output
    (files / "bad.csv").write_text("item_id,name,price\nA,x,0\n", encoding="utf-8")
    r = run("validate", files / "bad.csv", "--sales", files / "sales.csv", "--recipes", files / "recipes.csv")
    assert r.exit_code == 1 and "menu row 2: 'price' must be > 0" in r.output and "problem(s) found" in r.output
    (files / "m2.csv").write_text("item_id,name,price\nQ,x,5\n", encoding="utf-8")
    r = run("validate", files / "m2.csv", "--ingredients", files / "ingredients.csv", "--recipes", files / "recipes.csv")
    assert r.exit_code == 1 and "neither plate_cost nor a recipe" in r.output and "not on the menu" in r.output
