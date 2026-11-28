"""Command line interface (Typer)."""
from __future__ import annotations

import functools
import json
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Callable, Optional

import pandas as pd
import typer

from menu_margin_lab import __version__
from menu_margin_lab.analysis import analyze as run_analysis
from menu_margin_lab.config import Config
from menu_margin_lab.costing import cost_breakdown
from menu_margin_lab.io import cross_check, load_ingredients, load_menu, load_recipes, load_sales
from menu_margin_lab.models import MenuResult, frame_records
from menu_margin_lab.report.markdown import money, pct, render_cost, render_reprice
from menu_margin_lab.validation import DataError

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="Plate costs, menu-engineering classes, safe price suggestions and a repricing simulator.")


class Scope(str, Enum):
    """Group over which popularity and average margin are computed."""

    menu = "menu"
    category = "category"


class Format(str, Enum):
    """Report formats."""

    md = "md"
    json = "json"
    csv = "csv"


Path_ = Annotated[Path, typer.Argument(help="Path to the CSV file.")]
Ingredients = Annotated[Optional[Path], typer.Option("--ingredients", help="ingredients.csv")]
Recipes = Annotated[Optional[Path], typer.Option("--recipes", help="recipes.csv")]
AsOf = Annotated[Optional[str], typer.Option("--as-of", help="Last day of the window, YYYY-MM-DD (default: latest sales date).")]
Lookback = Annotated[int, typer.Option("--lookback-days", help="Window length in days.")]
ScopeOpt = Annotated[Scope, typer.Option("--scope", help="menu or category.")]
PopFactor = Annotated[float, typer.Option("--popularity-factor", help="In (0, 1].")]
Target = Annotated[float, typer.Option("--target-food-cost", help="Target plate cost share, in (0, 1).")]
MaxInc = Annotated[float, typer.Option("--max-increase", help="Largest single price increase, as a fraction.")]
RoundTo = Annotated[float, typer.Option("--round-to", help="Suggested prices round up to a multiple of this.")]
TaxRate = Annotated[float, typer.Option("--tax-rate", help="Tax rate, >= 0.")]
InclTax = Annotated[bool, typer.Option("--prices-include-tax", help="Displayed prices include tax.")]
Actual = Annotated[Optional[float], typer.Option("--actual-cost", help="Actual food cost for the window.")]
OutOpt = Annotated[Optional[Path], typer.Option("--out", help="Write the full report to this path.")]
FormatOpt = Annotated[Format, typer.Option("--format", help="md, json or csv.")]


def guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Turn DataError into friendly messages and exit code 1."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except DataError as exc:
            for problem in exc.problems:
                typer.echo(f"error: {problem}", err=True)
            raise typer.Exit(1) from None

    return wrapper


def _version(value: bool) -> None:
    if value:
        typer.echo(f"menumargin {__version__}")
        raise typer.Exit()


@app.callback()
def main(version: Annotated[bool, typer.Option("--version", callback=_version, is_eager=True,
                                               help="Show the version and exit.")] = False) -> None:
    """menumargin command line."""


def _config(as_of: str | None, lookback_days: int, scope: Scope, popularity_factor: float, target_food_cost: float,
            max_increase: float, round_to: float, tax_rate: float, prices_include_tax: bool,
            actual_cost: float | None, elasticity: float = -1.2) -> Config:
    parsed: date | None = None
    if as_of is not None:
        try:
            parsed = date.fromisoformat(as_of)
        except ValueError:
            raise typer.BadParameter(f"'{as_of}' is not a YYYY-MM-DD date", param_hint="--as-of") from None
    return Config(as_of=parsed, lookback_days=lookback_days, scope=scope.value, popularity_factor=popularity_factor,
                  target_food_cost=target_food_cost, max_increase=max_increase, round_to=round_to, tax_rate=tax_rate,
                  prices_include_tax=prices_include_tax, actual_cost=actual_cost, elasticity=elasticity)


def _load_costs(ingredients: Path | None, recipes: Path | None) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    if (ingredients is None) != (recipes is None):
        raise typer.BadParameter("--ingredients and --recipes must be given together")
    if ingredients is None or recipes is None:
        return None, None
    return load_ingredients(ingredients), load_recipes(recipes)


def _emit(text: str, out: Path | None) -> None:
    if out is None:
        typer.echo(text, nl=False)
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    typer.echo(f"Wrote {out}")


def _summary(result: MenuResult, top: int) -> None:
    k = result.kpis()
    typer.echo(f"As of {result.config.as_of}, window of {result.config.lookback_days} days")
    typer.echo(f"Units sold:     {k['total_units']:,.0f}")
    typer.echo(f"Net revenue:    {money(k['net_revenue'])}")
    typer.echo(f"Food cost:      {pct(k['overall_food_cost_pct'])}")
    typer.echo(f"Gross profit:   {money(k['gross_profit'])} (margin {pct(k['gross_margin'])})")
    typer.echo("Classes:        " + ", ".join(f"{c} {n}" for c, n in k["class_counts"].items() if n))
    tva = k["theoretical_vs_actual"]
    if tva:
        typer.echo(f"Actual cost:    {money(tva['actual_cost'])}; variance {money(tva['variance'])} ({pct(tva['variance_pct'])})")
    sg = result.price_suggestions().head(top)
    typer.echo(f"\nTop {len(sg)} price opportunities (static uplift, before demand response):")
    for _, r in sg.iterrows():
        flag = "" if r["reaches_target"] else " (still above target)"
        typer.echo(f"  {r['name']}: {money(r['price'])} -> {money(r['suggested_price'])}, uplift {money(r['static_profit_uplift'])}{flag}")
    review = result.items[result.items["class"].isin(["DOG", "NO DATA"])]
    typer.echo("\nItems to review (DOG and NO DATA):")
    for _, r in review.iterrows():
        typer.echo(f"  {r['name']} [{r['class']}]")
    for w in result.warnings:
        typer.echo(f"warning: {w}", err=True)


@app.command()
@guarded
def analyze(menu_csv: Path_, sales_csv: Path_, ingredients: Ingredients = None, recipes: Recipes = None,
            as_of: AsOf = None, lookback_days: Lookback = 90, scope: ScopeOpt = Scope.menu,
            popularity_factor: PopFactor = 0.70, target_food_cost: Target = 0.30, max_increase: MaxInc = 0.15,
            round_to: RoundTo = 0.05, tax_rate: TaxRate = 0.0, prices_include_tax: InclTax = False,
            actual_cost: Actual = None, fmt: Annotated[Format, typer.Option("--format", help="md, json or csv.")] = Format.md,
            out: OutOpt = None, top: Annotated[int, typer.Option("--top", help="Price opportunities to list.")] = 5) -> None:
    """Analyze a menu and its sales, print a summary and optionally write a report."""
    cfg = _config(as_of, lookback_days, scope, popularity_factor, target_food_cost, max_increase, round_to,
                  tax_rate, prices_include_tax, actual_cost)
    ing, rec = _load_costs(ingredients, recipes)
    result = run_analysis(load_menu(menu_csv), load_sales(sales_csv), ing, rec, cfg)
    _summary(result, top)
    if out is not None:
        text = {Format.md: result.to_markdown, Format.json: result.to_json, Format.csv: result.to_csv}[fmt]()
        _emit(text, out)


@app.command()
@guarded
def cost(ingredients_csv: Path_, recipes_csv: Path_, menu: Annotated[Optional[Path], typer.Option("--menu", help="menu.csv")] = None,
         fmt: Annotated[Format, typer.Option("--format", help="md, json or csv.")] = Format.md, out: OutOpt = None) -> None:
    """Show plate cost per item with an ingredient-level breakdown."""
    items, lines = cost_breakdown(load_ingredients(ingredients_csv), load_recipes(recipes_csv),
                                  load_menu(menu) if menu else None)
    if fmt is Format.md:
        text = render_cost(items, lines)
    elif fmt is Format.csv:
        text = lines.merge(items[["item_id", "plate_cost"]], on="item_id").to_csv(index=False, lineterminator="\n")
    else:
        recs = frame_records(items)
        for rec in recs:
            rec["lines"] = frame_records(lines[lines["item_id"] == rec["item_id"]].drop(columns="item_id"))
        text = json.dumps({"items": recs}, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    _emit(text, out)


@app.command()
@guarded
def reprice(menu_csv: Path_, sales_csv: Path_, apply_suggestions: Annotated[bool, typer.Option("--apply-suggestions")] = False,
            set_: Annotated[Optional[list[str]], typer.Option("--set", help="ITEM_ID=PRICE, repeatable.")] = None,
            elasticity: Annotated[float, typer.Option("--elasticity", help="Assumed price elasticity, <= 0.")] = -1.2,
            ingredients: Ingredients = None, recipes: Recipes = None, as_of: AsOf = None, lookback_days: Lookback = 90,
            scope: ScopeOpt = Scope.menu, popularity_factor: PopFactor = 0.70, target_food_cost: Target = 0.30,
            max_increase: MaxInc = 0.15, round_to: RoundTo = 0.05, tax_rate: TaxRate = 0.0,
            prices_include_tax: InclTax = False, actual_cost: Actual = None,
            fmt: Annotated[Format, typer.Option("--format", help="md, json or csv.")] = Format.md, out: OutOpt = None) -> None:
    """Simulate new prices with constant-elasticity demand (an estimate, not a forecast)."""
    if apply_suggestions == bool(set_):
        raise typer.BadParameter("give exactly one of --apply-suggestions or --set ITEM_ID=PRICE")
    cfg = _config(as_of, lookback_days, scope, popularity_factor, target_food_cost, max_increase, round_to,
                  tax_rate, prices_include_tax, actual_cost, elasticity)
    ing, rec = _load_costs(ingredients, recipes)
    result = run_analysis(load_menu(menu_csv), load_sales(sales_csv), ing, rec, cfg)
    prices: dict[str, float] = {}
    if apply_suggestions:
        sg = result.price_suggestions()
        prices = dict(zip(sg["item_id"], sg["suggested_price"]))
    for pair in set_ or []:
        item_id, sep, value = pair.partition("=")
        try:
            prices[item_id.strip()] = float(value)
        except ValueError:
            raise typer.BadParameter(f"'{pair}' is not ITEM_ID=PRICE", param_hint="--set") from None
        if not sep:
            raise typer.BadParameter(f"'{pair}' is not ITEM_ID=PRICE", param_hint="--set")
    sim = result.reprice(prices)
    if fmt is Format.md:
        text = render_reprice(sim)
    elif fmt is Format.csv:
        text = sim["items"].to_csv(index=False, lineterminator="\n")
    else:
        body = {"elasticity": sim["elasticity"], "elasticity_is_assumption": True, "notice": sim["notice"],
                "totals": sim["totals"], "items": frame_records(sim["items"])}
        text = json.dumps(body, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    _emit(text, out)
    if out is not None:
        typer.echo(sim["notice"])


@app.command()
def validate(menu_csv: Path_, sales: Annotated[Optional[Path], typer.Option("--sales")] = None,
             ingredients: Ingredients = None, recipes: Recipes = None) -> None:
    """Validate input files and print every problem with its row number."""
    errors: list[str] = []
    loaded: dict[str, pd.DataFrame | None] = {"menu": None, "sales": None, "ingredients": None, "recipes": None}
    for label, path, loader in (("menu", menu_csv, load_menu), ("sales", sales, load_sales),
                                ("ingredients", ingredients, load_ingredients), ("recipes", recipes, load_recipes)):
        if path is None:
            continue
        try:
            loaded[label] = loader(path)
        except DataError as exc:
            errors += exc.problems
    warnings: list[str] = []
    if loaded["menu"] is not None:
        more_errors, warnings = cross_check(loaded["menu"], loaded["sales"], loaded["ingredients"], loaded["recipes"])
        errors += more_errors
    for w in warnings:
        typer.echo(f"warning: {w}")
    for e in errors:
        typer.echo(f"error: {e}", err=True)
    if errors:
        typer.echo(f"{len(errors)} problem(s) found.", err=True)
        raise typer.Exit(1)
    typer.echo("All files are valid.")
