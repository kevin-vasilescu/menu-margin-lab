"""Row-numbered validation helpers shared by the loaders."""
from __future__ import annotations

import pandas as pd


class DataError(Exception):
    """Raised when an input file or configuration is invalid."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def require_columns(df: pd.DataFrame, required: list[str], label: str) -> None:
    """Raise DataError if the frame lacks required columns or has no rows."""
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise DataError([f"{label}: missing required column(s): {', '.join(missing)}"])
    if df.empty:
        raise DataError([f"{label}: file has no data rows"])


def row_no(index: int) -> int:
    """CSV line number of a zero-based data row (the header is line 1)."""
    return index + 2


def numeric(df: pd.DataFrame, col: str, label: str, problems: list[str],
            optional: bool = False) -> pd.Series:
    """Parse a column to float, recording row-numbered problems for bad cells."""
    raw = df[col]
    out = pd.to_numeric(raw, errors="coerce")
    blank = raw.astype(str).str.strip() == ""
    bad = out.isna() & ~(blank & optional)
    for i in df.index[bad]:
        problems.append(f"{label} row {row_no(int(i))}: '{col}' is not a number")
    return out.astype(float)


def duplicates(df: pd.DataFrame, col: str, label: str, problems: list[str]) -> None:
    """Record rows whose id repeats an earlier row."""
    for i in df.index[df[col].duplicated()]:
        problems.append(f"{label} row {row_no(int(i))}: duplicate {col} '{df.at[i, col]}'")


def non_empty_ids(df: pd.DataFrame, col: str, label: str, problems: list[str]) -> None:
    """Record rows with an empty id."""
    for i in df.index[df[col].str.strip() == ""]:
        problems.append(f"{label} row {row_no(int(i))}: '{col}' is empty")


def check_config(**values: float) -> list[str]:
    """Validate configuration numbers; return messages with the allowed range."""
    rules = {
        "popularity_factor": (lambda v: 0 < v <= 1, "must be in (0, 1]"),
        "target_food_cost": (lambda v: 0 < v < 1, "must be in (0, 1)"),
        "max_increase": (lambda v: v >= 0, "must be >= 0"),
        "round_to": (lambda v: v > 0, "must be > 0"),
        "tax_rate": (lambda v: v >= 0, "must be >= 0"),
        "elasticity": (lambda v: v <= 0, "must be <= 0"),
        "lookback_days": (lambda v: v >= 1, "must be >= 1"),
    }
    return [f"config: {k}={v} invalid, {rules[k][1]}" for k, v in values.items()
            if not rules[k][0](v)]
