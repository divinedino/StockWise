"""Analytics queries and Plotly figures, tenant-scoped.

Queries live here so every aggregation filters on business_id exactly like the
CRUD services do; the page routes only hand the results to templates.
"""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.orm import Session

from ..models.category import Category
from ..models.product import Product
from ..models.sale import Sale, SaleItem

_MONEY = Numeric(14, 2)
_TEXT = "#e7eefc"
_GRID = "rgba(148, 178, 255, 0.15)"


def daily_revenue(db: Session, business_id: int, days: int = 30) -> list[tuple[str, Decimal, int]]:
    """One row per day that had sales: (iso date, revenue, sale count)."""
    cutoff = (date.today() - timedelta(days=days - 1)).isoformat()
    rows = db.execute(
        select(
            func.date(Sale.created_at).label("day"),
            cast(func.sum(Sale.total_amount), _MONEY),
            func.count(Sale.id),
        )
        .where(Sale.business_id == business_id, func.date(Sale.created_at) >= cutoff)
        .group_by("day")
        .order_by("day")
    ).all()
    return [(str(row[0]), Decimal(row[1] or 0), int(row[2] or 0)) for row in rows]


def top_products(
    db: Session, business_id: int, limit: int = 8
) -> list[tuple[str, int, Decimal]]:
    """Best sellers by revenue: (product name, units sold, revenue)."""
    rows = db.execute(
        select(
            Product.name,
            cast(func.sum(SaleItem.quantity), _MONEY),
            cast(func.sum(SaleItem.line_total), _MONEY),
        )
        .join(SaleItem, SaleItem.product_id == Product.id)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .where(Sale.business_id == business_id)
        .group_by(Product.id, Product.name)
        .order_by(cast(func.sum(SaleItem.line_total), _MONEY).desc())
        .limit(limit)
    ).all()
    return [(row[0], int(row[1] or 0), Decimal(row[2] or 0)) for row in rows]


def revenue_by_category(db: Session, business_id: int) -> list[tuple[str, Decimal]]:
    """Revenue grouped by product category, blanks labelled 'Uncategorised'."""
    rows = db.execute(
        select(
            func.coalesce(Category.name, "Uncategorised"),
            cast(func.sum(SaleItem.line_total), _MONEY),
        )
        .select_from(SaleItem)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .join(Category, Category.id == Product.category_id, isouter=True)
        .where(Sale.business_id == business_id)
        .group_by(func.coalesce(Category.name, "Uncategorised"))
        .order_by(cast(func.sum(SaleItem.line_total), _MONEY).desc())
    ).all()
    return [(row[0], Decimal(row[1] or 0)) for row in rows]


def _style(figure) -> None:
    figure.update_layout(
        paper_bgcolor="rgba(0, 0, 0, 0)",
        plot_bgcolor="rgba(0, 0, 0, 0)",
        font={"color": _TEXT},
        margin={"l": 48, "r": 16, "t": 24, "b": 40},
        showlegend=False,
    )
    figure.update_xaxes(gridcolor=_GRID, color=_TEXT)
    figure.update_yaxes(gridcolor=_GRID, color=_TEXT)


def revenue_trend_chart(db: Session, business_id: int, days: int = 30) -> str:
    """A Plotly figure (JSON) with zero-filled daily revenue over `days`."""
    import json

    import plotly.graph_objects as go

    sums = {day: float(revenue) for day, revenue, _ in daily_revenue(db, business_id, days)}
    today = date.today()
    x = [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]
    y = [sums.get(day, 0) for day in x]

    figure = go.Figure(go.Scatter(x=x, y=y, mode="lines+markers", fill="tozeroy", line={"color": "#3f8cff"}))
    figure.update_layout(title=f"Revenue, last {days} days")
    _style(figure)
    return figure.to_json()


def top_products_chart(db: Session, business_id: int, limit: int = 8) -> str:
    import plotly.graph_objects as go

    rows = top_products(db, business_id, limit)
    figure = go.Figure(
        go.Bar(x=[r[0] for r in rows], y=[float(r[2]) for r in rows], marker_color="#3f8cff")
    )
    figure.update_layout(title="Top products by revenue")
    _style(figure)
    return figure.to_json()


def category_revenue_chart(db: Session, business_id: int) -> str:
    import plotly.graph_objects as go

    rows = revenue_by_category(db, business_id)
    figure = go.Figure(
        go.Pie(
            labels=[r[0] for r in rows],
            values=[float(r[1]) for r in rows],
            hole=0.45,
            marker={"colors": ["#3f8cff", "#6fe0a4", "#ffd166", "#ff6b6b", "#9fb0cd"]},
            textinfo="label+percent",
        )
    )
    figure.update_layout(title="Revenue by category")
    _style(figure)
    return figure.to_json()
