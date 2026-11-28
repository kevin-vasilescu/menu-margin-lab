"""menu-margin-lab: plate costs, menu engineering and safe price suggestions."""
from menu_margin_lab.analysis import analyze
from menu_margin_lab.config import Config
from menu_margin_lab.costing import plate_costs
from menu_margin_lab.io import load_ingredients, load_menu, load_recipes, load_sales
from menu_margin_lab.models import MenuResult
from menu_margin_lab.pricing import suggest_price

__version__ = "0.1.0"

__all__ = [
    "Config", "MenuResult", "analyze", "load_ingredients", "load_menu", "load_recipes",
    "load_sales", "plate_costs", "suggest_price", "__version__",
]
