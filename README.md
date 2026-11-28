# menu-margin-lab

Turn a menu, recipes and a sales export into plate costs, menu-engineering classes, safe price suggestions and a repricing simulator.

## Status

Early development (v0.1.0 core). The calculation core is implemented and tested. CSV loading, the `menumargin` CLI, reports and sample data are not built yet.

## Why this exists

Restaurant owners, chefs and cafe managers can usually export item sales from their POS and keep a spreadsheet of recipes and ingredient prices. This project aims to answer which dishes make money, which ones quietly lose it, and which prices to change first.

## What works today

Small pure functions in `src/menu_margin_lab/`:

| Module | Functions |
| --- | --- |
| `costing.py` | `unit_cost_usable`, `plate_cost`, `net_price`, `food_cost_pct` |
| `classification.py` | `popularity_threshold`, `weighted_cm`, `classify_item`, `ACTIONS` |
| `pricing.py` | `ceil_to_step`, `suggest_price` |
| `scenarios.py` | `reprice_item`, `variance` |

```python
from menu_margin_lab.pricing import suggest_price

s = suggest_price(price=10, cost=5, units=300)
print(s.suggested_price, s.reaches_target)
```

## How the math works

- Usable unit cost = pack_cost / (pack_qty x yield_pct). Plate cost is the sum of quantity x unit cost.
- Net price = price / (1 + tax_rate) when prices include tax. Contribution margin (CM) = net price - plate cost.
- Menu engineering (Kasavana-Smith): an item is popular if its sales mix >= popularity_factor / N, and high margin if its CM >= the units-weighted average CM. This gives STAR, PLOWHORSE, PUZZLE or DOG, or NO DATA when the group has no sales.
- Price suggestions apply only when food cost exceeds the target. The suggestion is the lower of the target price and the capped increase, rounded up to the price step.
- The repricing simulator uses constant elasticity, q' = q x (p'/p)^e. The default elasticity of -1.2 is an assumption, and the result is an estimate, not a forecast.

## Development

```
python -m venv .venv
pip install pytest
pip install -e .
pytest
```

## Confidentiality

Plate costs and supplier prices are commercially sensitive. Do not commit real cost or sales exports to this repository.

## Limitations

- The matrix is a classic heuristic from the 1980s, not a causal model.
- It ignores modifiers, combos, dayparts, discounts, comps and cannibalization between dishes.
- Sales are valued at list price.
- Elasticity is an assumption; replace it with your own evidence.
- Plate costs are only as accurate as your recipes and ingredient prices.
- One currency. No labor or overhead in margins.

## Roadmap

- CSV loaders with row-numbered validation
- End-to-end `analyze()` and the `menumargin` CLI
- Markdown, JSON, HTML and XLSX reports
- Sample data generator, CI workflow and a release

## License

MIT. See [LICENSE](LICENSE).
