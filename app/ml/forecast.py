"""Demand projection over a short horizon.

Two paths, chosen by how much history exists:

- "average": mean daily units over the observed span times the horizon. Used
  for young products where a regression would only memorise noise.
- "trend": a scikit-learn linear regression on (day index, pseudo-weekday
  harmonics) fitted to the daily series, summed over the next `horizon` days
  with negative predictions clamped to zero.

Both paths are deterministic; no randomness is involved anywhere.
"""

from collections.abc import Sequence

import numpy as np
from sklearn.linear_model import LinearRegression

MIN_REGRESSION_POINTS = 14
_MINIMUM_REORDER = 1  # never recommend ordering a fraction of a unit


def project_demand(daily_units: Sequence[int], horizon: int) -> tuple[int, str]:
    """Return (projected units over `horizon` days, method name)."""
    if horizon <= 0:
        raise ValueError("horizon must be positive")
    if not daily_units:
        return 0, "no-history"

    units = np.asarray(daily_units, dtype=float)
    total = float(units.sum())
    if total <= 0:
        return 0, "no-history"

    n = len(units)
    if n < MIN_REGRESSION_POINTS:
        projected = total / n * horizon
        return max(0, int(round(projected))), "average"

    day_index = np.arange(n, dtype=float).reshape(-1, 1)
    design = np.hstack([day_index, _weekday_terms(np.arange(n))])
    model = LinearRegression()
    model.fit(design, units)

    future_days = np.arange(n, n + horizon)
    future_design = np.hstack([future_days.reshape(-1, 1), _weekday_terms(future_days)])
    predictions = np.maximum(model.predict(future_design), 0.0)
    return int(round(float(predictions.sum()))), "trend"


def daily_rate(daily_units: Sequence[int]) -> float:
    """Mean units per day over the observed span (0.0 when there is no span)."""
    if not daily_units:
        return 0.0
    return float(sum(daily_units)) / len(daily_units)


def suggested_reorder(stock: int, projected_demand: int) -> int:
    """Units to buy so projected demand is covered, never below one unit."""
    shortfall = projected_demand - stock
    if shortfall <= 0:
        return 0
    return max(_MINIMUM_REORDER, shortfall)


def _weekday_terms(day_numbers: np.ndarray) -> np.ndarray:
    """Two harmonic columns encoding a repeating 7-day cycle.

    The cycle is anchored to the series start rather than a calendar weekday,
    which keeps the features stable when history begins mid-week.
    """
    angle = 2 * np.pi * (day_numbers % 7) / 7
    return np.column_stack([np.sin(angle), np.cos(angle)])
