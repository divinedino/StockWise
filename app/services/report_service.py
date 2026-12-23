"""Analytics queries and Plotly figures, tenant-scoped.

Queries live here so every aggregation filters on business_id exactly like the
CRUD services do; the page routes only hand the results to templates.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.orm import Session

from ..models.category import Category
from ..models.product import Product
from ..models.sale import Sale, SaleItem

_MONEY = Numeric(14, 2)
_TEXT = "#66706a"
_GRID = "rgba(41, 37, 36, 0.08)"


def daily_revenue(db: Session, business_id: int, days: int = 30) -> list[tuple[str, Decimal, int]]:
    """One row per day that had sales: (iso date, revenue, sale count)."""
    cutoff = datetime.combine(date.today() - timedelta(days=days - 1), time.min)
    rows = db.execute(
        select(
            func.date(Sale.created_at).label("day"),
            cast(func.sum(Sale.total_amount), _MONEY),
            func.count(Sale.id),
        )
        .where(Sale.business_id == business_id, Sale.created_at >= cutoff)
        .group_by("day")
        .order_by("day")
    ).all()
    return [(str(row[0]), Decimal(row[1] or 0), int(row[2] or 0)) for row in rows]


def top_products_with_ids(
    db: Session, business_id: int, limit: int = 8, days: int | None = None
) -> list[tuple[int, str, int, Decimal]]:
    """Best sellers by revenue including product id: (id, name, units sold, revenue)."""
    stmt = (
        select(
            Product.id,
            Product.name,
            cast(func.sum(SaleItem.quantity), _MONEY),
            cast(func.sum(SaleItem.line_total), _MONEY),
        )
        .join(SaleItem, SaleItem.product_id == Product.id)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .where(Sale.business_id == business_id)
    )
    if days is not None:
        cutoff = datetime.combine(date.today() - timedelta(days=days - 1), time.min)
        stmt = stmt.where(Sale.created_at >= cutoff)
    rows = db.execute(
        stmt.group_by(Product.id, Product.name)
        .order_by(cast(func.sum(SaleItem.line_total), _MONEY).desc())
        .limit(limit)
    ).all()
    return [(int(row[0]), row[1], int(row[2] or 0), Decimal(row[3] or 0)) for row in rows]


def top_products(
    db: Session, business_id: int, limit: int = 8, days: int | None = None
) -> list[tuple[str, int, Decimal]]:
    """Best sellers by revenue: (product name, units sold, revenue)."""
    return [
        (name, units, revenue)
        for _, name, units, revenue in top_products_with_ids(
            db, business_id, limit=limit, days=days
        )
    ]


def revenue_by_category(
    db: Session, business_id: int, days: int | None = None
) -> list[tuple[str, Decimal]]:
    """Revenue grouped by product category, blanks labelled 'Uncategorised'."""
    stmt = (
        select(
            Category.name,
            cast(func.sum(SaleItem.line_total), _MONEY),
        )
        .select_from(SaleItem)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .join(Category, Category.id == Product.category_id, isouter=True)
        .where(Sale.business_id == business_id)
    )
    if days is not None:
        cutoff = datetime.combine(date.today() - timedelta(days=days - 1), time.min)
        stmt = stmt.where(Sale.created_at >= cutoff)
    rows = db.execute(
        stmt.group_by(Category.name)
        .order_by(cast(func.sum(SaleItem.line_total), _MONEY).desc())
    ).all()
    return [
        (row[0] if row[0] is not None else "Uncategorised", Decimal(row[1] or 0))
        for row in rows
    ]


def _period_delta(current: float, previous: float) -> dict[str, str]:
    """Compare current period metric against previous period."""
    if previous <= 0:
        return {"text": "", "tone": "flat"}
    pct = round(((current - previous) / previous) * 100)
    if pct > 0:
        return {"text": f"↑ +{pct}% vs previous period", "tone": "up"}
    if pct < 0:
        return {"text": f"↓ {pct}% vs previous period", "tone": "down"}
    return {"text": "0% vs previous period", "tone": "flat"}


def period_summary(db: Session, business_id: int, days: int = 30) -> dict:
    """KPI summary and period-over-period comparisons for all 4 cards."""
    today = date.today()
    cur_start = datetime.combine(today - timedelta(days=days - 1), time.min)
    prev_start = datetime.combine(today - timedelta(days=(days * 2) - 1), time.min)
    prev_end_excl = datetime.combine(today - timedelta(days=days - 1), time.min)

    cur_row = db.execute(
        select(
            func.count(Sale.id),
            cast(func.coalesce(func.sum(Sale.total_amount), 0), _MONEY),
        ).where(Sale.business_id == business_id, Sale.created_at >= cur_start)
    ).one()
    sale_count = int(cur_row[0] or 0)
    total_revenue = Decimal(cur_row[1] or 0)

    units_sold = int(
        db.scalar(
            select(func.coalesce(func.sum(SaleItem.quantity), 0))
            .join(Sale, Sale.id == SaleItem.sale_id)
            .where(Sale.business_id == business_id, Sale.created_at >= cur_start)
        )
        or 0
    )

    prev_row = db.execute(
        select(
            func.count(Sale.id),
            cast(func.coalesce(func.sum(Sale.total_amount), 0), _MONEY),
        ).where(
            Sale.business_id == business_id,
            Sale.created_at >= prev_start,
            Sale.created_at < prev_end_excl,
        )
    ).one()
    prev_sale_count = int(prev_row[0] or 0)
    prev_revenue = Decimal(prev_row[1] or 0)
    prev_units_sold = int(
        db.scalar(
            select(func.coalesce(func.sum(SaleItem.quantity), 0))
            .join(Sale, Sale.id == SaleItem.sale_id)
            .where(
                Sale.business_id == business_id,
                Sale.created_at >= prev_start,
                Sale.created_at < prev_end_excl,
            )
        )
        or 0
    )

    avg_order_value = (total_revenue / sale_count) if sale_count > 0 else Decimal("0.00")
    prev_aov = (float(prev_revenue) / prev_sale_count) if prev_sale_count > 0 else 0.0

    return {
        "total_revenue": total_revenue,
        "sale_count": sale_count,
        "units_sold": units_sold,
        "avg_order_value": avg_order_value,
        "revenue_trend": _period_delta(float(total_revenue), float(prev_revenue)),
        "sales_trend": _period_delta(float(sale_count), float(prev_sale_count)),
        "units_trend": _period_delta(float(units_sold), float(prev_units_sold)),
        "aov_trend": _period_delta(float(avg_order_value), prev_aov),
    }


def _style(figure) -> None:
    figure.update_layout(
        paper_bgcolor="rgba(0, 0, 0, 0)",
        plot_bgcolor="rgba(0, 0, 0, 0)",
        font={"color": _TEXT, "size": 12},
        margin={"l": 48, "r": 16, "t": 24, "b": 40},
        showlegend=False,
    )
    figure.update_xaxes(gridcolor=_GRID, color=_TEXT, tickfont={"color": _TEXT, "size": 12})
    figure.update_yaxes(gridcolor=_GRID, color=_TEXT, tickfont={"color": _TEXT, "size": 12})


def has_sales_in_period(db: Session, business_id: int, days: int = 30) -> bool:
    """True when at least one sale exists in the selected `days` window."""
    cutoff = datetime.combine(date.today() - timedelta(days=days - 1), time.min)
    count = (
        db.scalar(
            select(func.count())
            .select_from(Sale)
            .where(Sale.business_id == business_id, Sale.created_at >= cutoff)
        )
        or 0
    )
    return count > 0


def revenue_trend_chart(
    db: Session, business_id: int, days: int = 30, currency_symbol: str = ""
) -> str:
    """A Plotly figure (JSON) with daily revenue, sale-count tooltips, and clean scaling."""
    import plotly.graph_objects as go

    daily_rows = daily_revenue(db, business_id, days)
    sums = {day: float(revenue) for day, revenue, _ in daily_rows}
    counts_by_day = {day: count for day, _, count in daily_rows}

    today = date.today()
    x = [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]
    y = [sums.get(day, 0.0) for day in x]
    counts = [counts_by_day.get(day, 0) for day in x]
    marker_sizes = [9 if value > 0 else 0 for value in y]

    max_y = max(y) if y else 0.0
    y_upper = max_y * 1.18 if max_y > 0 else 100.0

    figure = go.Figure(
        go.Scatter(
            x=x,
            y=y,
            customdata=counts,
            mode="lines+markers",
            fill="tozeroy",
            fillcolor="rgba(220, 98, 60, 0.14)",
            line={"color": "#dc623c", "width": 2.5, "shape": "linear"},
            marker={
                "color": "#dc623c",
                "size": marker_sizes,
                "line": {"color": "#ffffff", "width": 2},
            },
            hovertemplate=(
                f"<b>%{{x|%b %d, %Y}}</b><br>"
                f"Revenue: {currency_symbol}%{{y:,.2f}}<br>"
                f"Sales: %{{customdata}}<extra></extra>"
            ),
        )
    )
    figure.update_layout(
        title="",
        hovermode="closest",
        hoverlabel={
            "bgcolor": "#142e23",
            "bordercolor": "#dc623c",
            "font": {"color": "#ffffff", "size": 12},
        },
    )
    _style(figure)
    figure.update_xaxes(
        tickformat="%b %Y" if days >= 365 else "%b %d",
        nticks=7,
        showspikes=True,
        spikecolor="rgba(220, 98, 60, 0.35)",
        spikethickness=1,
    )
    figure.update_yaxes(
        rangemode="tozero",
        range=[0, y_upper],
        tickprefix=currency_symbol,
        separatethousands=True,
    )
    return figure.to_json()


def top_products_chart(
    db: Session, business_id: int, limit: int = 8, days: int | None = None, currency_symbol: str = ""
) -> str:
    import plotly.graph_objects as go

    rows = list(reversed(top_products(db, business_id, limit, days=days)))
    colors = ["#142e23" if i == len(rows) - 1 else "#82b098" for i in range(len(rows))]
    figure = go.Figure(
        go.Bar(
            x=[float(r[2]) for r in rows],
            y=[r[0] for r in rows],
            orientation="h",
            marker_color=colors,
            hovertemplate=f"<b>%{{y}}</b><br>Revenue: {currency_symbol}%{{x:,.2f}}<extra></extra>",
        )
    )
    figure.update_layout(
        title="",
        hoverlabel={"bgcolor": "#142e23", "font": {"color": "#ffffff", "size": 12}},
    )
    _style(figure)
    figure.update_layout(margin={"l": 100, "r": 20, "t": 12, "b": 32})
    figure.update_xaxes(tickprefix=currency_symbol, separatethousands=True)
    return figure.to_json()


def category_revenue_chart(
    db: Session, business_id: int, days: int | None = None, currency_symbol: str = ""
) -> str:
    import plotly.graph_objects as go

    rows = revenue_by_category(db, business_id, days=days)
    figure = go.Figure(
        go.Pie(
            labels=[r[0] for r in rows],
            values=[float(r[1]) for r in rows],
            hole=0.6,
            marker={"colors": ["#dc623c", "#142e23", "#15803d", "#d97706", "#6ea388"]},
            textinfo="percent",
            hovertemplate=f"<b>%{{label}}</b><br>{currency_symbol}%{{value:,.2f}} (%{{percent}})<extra></extra>",
        )
    )
    figure.update_layout(
        title="",
        showlegend=True,
        legend={"orientation": "v", "yanchor": "middle", "y": 0.5, "font": {"color": _TEXT, "size": 12}},
        hoverlabel={"bgcolor": "#142e23", "font": {"color": "#ffffff", "size": 12}},
    )
    figure.update_layout(
        paper_bgcolor="rgba(0, 0, 0, 0)",
        plot_bgcolor="rgba(0, 0, 0, 0)",
        font={"color": _TEXT, "size": 12},
        margin={"l": 12, "r": 12, "t": 12, "b": 12},
    )
    return figure.to_json()
