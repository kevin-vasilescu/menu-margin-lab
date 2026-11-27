"""Kasavana-Smith menu-engineering matrix."""
from __future__ import annotations

TOL = 1e-9
ACTIONS = {
    "STAR": "Protect: keep price, quality and menu position stable",
    "PLOWHORSE": "Raise price modestly or reduce cost or portion, keep it visible",
    "PUZZLE": "Promote: better placement, a clearer name, staff recommendation, or a small price cut",
    "DOG": "Remove, replace, or rework the recipe",
    "NO DATA": "No sales in the window: review whether to keep the item",
}


def popularity_threshold(factor: float, n_items: int) -> float:
    """Popularity cutoff for mix share: factor / N."""
    return factor / n_items


def weighted_cm(units: list[float], cms: list[float]) -> float | None:
    """Units-weighted average contribution margin; None if no units."""
    total = sum(units)
    return None if total == 0 else sum(u * c for u, c in zip(units, cms)) / total


def classify_item(mix: float | None, cm: float, threshold: float, cm_avg: float | None) -> str:
    """Return STAR, PLOWHORSE, PUZZLE, DOG or NO DATA."""
    if mix is None or cm_avg is None:
        return "NO DATA"
    popular = mix >= threshold - TOL
    high = cm >= cm_avg - TOL
    if popular:
        return "STAR" if high else "PLOWHORSE"
    return "PUZZLE" if high else "DOG"
