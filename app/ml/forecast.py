"""Demand projection using outlier-capped exponential smoothing.

- Daily demand is measured over the full calendar span (including zero-sales days).
- Single-day bulk outliers are capped at 3x the median non-zero day.
- Future demand is projected with single exponential smoothing (alpha = 0.3),
  along with a low/high range derived from capped daily variability.
"""

import math
from collections.abc import Sequence

import numpy as np

_MINIMUM_REORDER = 1
DEFAULT_ALPHA = 0.3


def cap_outliers(daily_units: Sequence[int | float]) -> list[float]:
    """Cap any day at 3x the median non-zero day so bulk spikes don't dominate."""
    if not daily_units:
        return []
    non_zero = [float(u) for u in daily_units if u > 0]
    if not non_zero:
        return [0.0 for _ in daily_units]
    median = float(np.median(non_zero))
    cap = 3.0 * median
    return [min(float(u), cap) for u in daily_units]


def exponential_smoothing(series: Sequence[float], alpha: float = DEFAULT_ALPHA) -> float:
    """Single exponential smoothing returning the latest smoothed daily rate."""
    if not series:
        return 0.0
    level = float(series[0])
    for value in series[1:]:
        level = alpha * float(value) + (1.0 - alpha) * level
    return max(0.0, level)


def forecast_series(
    daily_units: Sequence[int], horizon: int, alpha: float = DEFAULT_ALPHA
) -> dict:
    """Project demand over `horizon` days with low/high bounds."""
    if horizon <= 0:
        raise ValueError("horizon must be positive")
    if not daily_units or sum(daily_units) <= 0:
        return {
            "rate": 0.0,
            "projected": 0,
            "low": 0,
            "high": 0,
            "method": "no-history",
            "method_label": "No sales history",
        }

    capped = cap_outliers(daily_units)
    rate = exponential_smoothing(capped, alpha=alpha)
    std = float(np.std(capped)) if len(capped) >= 2 else 0.0

    projected = max(0, int(round(rate * horizon)))
    daily_low = max(0.0, rate - 0.5 * std)
    daily_high = rate + 0.5 * std
    low = max(0, int(round(daily_low * horizon)))
    high = max(projected, int(round(daily_high * horizon)))

    return {
        "rate": rate,
        "projected": projected,
        "low": low,
        "high": high,
        "method": "exponential-smoothing",
        "method_label": "Smoothed average",
    }


def project_demand(daily_units: Sequence[int], horizon: int) -> tuple[int, str]:
    """Return (projected units over `horizon` days, method name)."""
    result = forecast_series(daily_units, horizon)
    return result["projected"], result["method"]


def daily_rate(daily_units: Sequence[int]) -> float:
    """Smoothed daily rate over the observed span (0.0 when empty or zero)."""
    if not daily_units or sum(daily_units) <= 0:
        return 0.0
    return exponential_smoothing(cap_outliers(daily_units))


def reorder_quantity(
    stock: int,
    avg_daily_demand: float,
    lead_time_days: int = 3,
    safety_stock: int = 2,
    horizon_days: int = 7,
) -> int:
    """Reorder = avg daily demand * (lead time + horizon) + safety stock - stock, >= 0."""
    if avg_daily_demand <= 0:
        return 0
    target = avg_daily_demand * (lead_time_days + horizon_days) + safety_stock
    shortfall = math.ceil(target - stock)
    return max(0, shortfall)


def suggested_reorder(stock: int, projected_demand: int) -> int:
    """Legacy helper: units to buy so projected demand is covered."""
    shortfall = projected_demand - stock
    if shortfall <= 0:
        return 0
    return max(_MINIMUM_REORDER, shortfall)


def confidence_level(history_days: int, total_sales: int) -> str:
    """Low under 14 days or under 5 sales, Medium 14-60 days, High above 60 days."""
    if history_days < 14 or total_sales < 5:
        return "Low"
    if history_days <= 60:
        return "Medium"
    return "High"
