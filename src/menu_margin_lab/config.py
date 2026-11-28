"""Analysis configuration."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from menu_margin_lab.validation import DataError, check_config


@dataclass(frozen=True)
class Config:
    """Analysis settings. See docs/formulas.md for how each one is used.

    Attributes:
        as_of: Last day of the sales window; defaults to the latest sales date.
        lookback_days: Window length; the window is (as_of - lookback_days, as_of].
        scope: "menu" or "category": the group for popularity and average margin.
        popularity_factor: Share of an even split an item needs to count as popular.
        target_food_cost: Target plate cost as a share of net price.
        max_increase: Largest single price increase suggested, as a fraction.
        round_to: Suggested prices are rounded up to a multiple of this.
        tax_rate: Tax rate; prices are only divided by it if prices_include_tax.
        prices_include_tax: Whether displayed prices include tax.
        actual_cost: Optional actual food cost for the window, for variance.
        elasticity: Price elasticity of demand used by reprice (an assumption).
    """

    as_of: date | None = None
    lookback_days: int = 90
    scope: str = "menu"
    popularity_factor: float = 0.70
    target_food_cost: float = 0.30
    max_increase: float = 0.15
    round_to: float = 0.05
    tax_rate: float = 0.0
    prices_include_tax: bool = False
    actual_cost: float | None = None
    elasticity: float = -1.2

    def __post_init__(self) -> None:
        problems = check_config(
            popularity_factor=self.popularity_factor, target_food_cost=self.target_food_cost,
            max_increase=self.max_increase, round_to=self.round_to, tax_rate=self.tax_rate,
            elasticity=self.elasticity, lookback_days=self.lookback_days)
        if self.scope not in ("menu", "category"):
            problems.append(f"config: scope={self.scope!r} invalid, must be 'menu' or 'category'")
        if self.actual_cost is not None and self.actual_cost < 0:
            problems.append(f"config: actual_cost={self.actual_cost} invalid, must be >= 0")
        if problems:
            raise DataError(problems)

    @property
    def k(self) -> float:
        """Divisor that turns a displayed price into a net price."""
        return 1 + self.tax_rate if self.prices_include_tax else 1.0
