"""Demand forecasting and replenishment recommendations, tenant-scoped."""

import math
from datetime import date, timedelta
from typing import Iterable

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from ..ml import forecast as ml
from ..models.product import Product
from ..models.sale import Sale, SaleItem

HORIZON_DAYS = 7


def _daily_units_by_product(db: Session, business_id: int) -> dict[int, dict[str, int]]:
    """iso-date -> units sold, per product, for this business only."""
    rows = db.execute(
        select(
            SaleItem.product_id,
            func.date(Sale.created_at).label("day"),
            cast(func.sum(SaleItem.quantity), Integer),
        )
        .join(Sale, Sale.id == SaleItem.sale_id)
        .where(Sale.business_id == business_id)
        .group_by(SaleItem.product_id, "day")
    ).all()
    history: dict[int, dict[str, int]] = {}
    for product_id, day, units in rows:
        history.setdefault(product_id, {})[str(day)] = int(units or 0)
    return history


def _zero_filled_series(sale_days: dict[str, int]) -> list[int]:
    """Daily units from the first sale day through today, gaps as zeros."""
    if not sale_days:
        return []
    first = min(sale_days).split("-")
    start = date(int(first[0]), int(first[1]), int(first[2]))
    span = (date.today() - start).days + 1
    return [sale_days.get((start + timedelta(days=offset)).isoformat(), 0) for offset in range(span)]


def recommendations(db: Session, business_id: int) -> list[dict]:
    """One row per product with demand insight, worst cover first."""
    products: Iterable[Product] = db.scalars(
        select(Product).where(Product.business_id == business_id).order_by(Product.name)
    )
    sale_days = _daily_units_by_product(db, business_id)

    rows = []
    for product in products:
        series = _zero_filled_series(sale_days.get(product.id, {}))
        projected, method = ml.project_demand(series, HORIZON_DAYS)
        rate = ml.daily_rate(series)
        cover_days = None if rate <= 0 else math.inf if product.quantity_in_stock == 0 else product.quantity_in_stock / rate
        rows.append(
            {
                "product": product,
                "stock": product.quantity_in_stock,
                "projected": projected,
                "cover_days": cover_days,
                "reorder": ml.suggested_reorder(product.quantity_in_stock, projected),
                "method": method,
            }
        )

    rows.sort(key=lambda row: (row["cover_days"] is None, row["cover_days"] if row["cover_days"] is not None else 0))
    return rows


def needs_attention(row: dict) -> bool:
    """True when a row should be highlighted on the page."""
    return row["reorder"] > 0
