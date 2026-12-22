"""Demand forecasting and replenishment recommendations, tenant-scoped."""

from datetime import date, timedelta
from typing import Iterable

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from ..ml import forecast as ml
from ..models.product import Product
from ..models.sale import Sale, SaleItem

HORIZON_DAYS = 7
DEFAULT_LEAD_TIME_DAYS = 3
DEFAULT_SAFETY_STOCK = 2


def _daily_units_by_product(db: Session, business_id: int) -> tuple[dict[int, dict[str, int]], date | None, int]:
    """Return (product_id -> {iso_date: units}, earliest_sale_date, total_sale_count)."""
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
    earliest: date | None = None
    for product_id, raw_day, units in rows:
        day_str = str(raw_day)
        history.setdefault(product_id, {})[day_str] = int(units or 0)
        d = date.fromisoformat(day_str)
        if earliest is None or d < earliest:
            earliest = d

    total_sales = int(
        db.scalar(select(func.count()).select_from(Sale).where(Sale.business_id == business_id))
        or 0
    )
    return history, earliest, total_sales


def _window_series(sale_days: dict[str, int], start: date | None, end: date) -> list[int]:
    """Daily units over the shared [start .. end] calendar window, gaps as zeros."""
    if start is None or start > end:
        return []
    span = (end - start).days + 1
    return [sale_days.get((start + timedelta(days=offset)).isoformat(), 0) for offset in range(span)]


def history_stats(db: Session, business_id: int) -> dict:
    """Return overall history span, sale count, and confidence level."""
    _, earliest, total_sales = _daily_units_by_product(db, business_id)
    today = date.today()
    history_days = (today - earliest).days + 1 if earliest is not None else 0
    confidence = ml.confidence_level(history_days, total_sales)
    return {
        "history_days": history_days,
        "total_sales": total_sales,
        "confidence": confidence,
    }


def recommendations(
    db: Session,
    business_id: int,
    *,
    horizon_days: int = HORIZON_DAYS,
    lead_time_days: int = DEFAULT_LEAD_TIME_DAYS,
    safety_stock: int = DEFAULT_SAFETY_STOCK,
    search: str | None = None,
) -> list[dict]:
    """One row per product over the shared business window, highest risk first."""
    stmt = select(Product).where(Product.business_id == business_id).order_by(Product.name)
    if search:
        stmt = stmt.where(Product.name.ilike(f"%{search.strip()}%"))
    products: Iterable[Product] = list(db.scalars(stmt))

    sale_days, earliest, total_sales = _daily_units_by_product(db, business_id)
    today = date.today()
    history_days = (today - earliest).days + 1 if earliest is not None else 0
    confidence = ml.confidence_level(history_days, total_sales)

    rows = []
    for product in products:
        series = _window_series(sale_days.get(product.id, {}), earliest, today)
        fc = ml.forecast_series(series, horizon_days)
        rate = fc["rate"]
        projected = fc["projected"]
        cover_days = None if rate <= 0 else (product.quantity_in_stock / rate)
        reorder = ml.reorder_quantity(
            product.quantity_in_stock,
            rate,
            lead_time_days=lead_time_days,
            safety_stock=safety_stock,
            horizon_days=horizon_days,
        )
        shortfall = max(0, projected - product.quantity_in_stock)

        if reorder > 0 or (cover_days is not None and cover_days <= lead_time_days + 3):
            risk = "Reorder"
        elif cover_days is not None and cover_days <= horizon_days + lead_time_days + 7:
            risk = "Watch"
        else:
            risk = "OK"

        if cover_days is None:
            stockout_label = "—"
        elif product.quantity_in_stock == 0:
            stockout_label = "Out now"
        elif cover_days <= 90:
            stockout_label = (today + timedelta(days=int(round(cover_days)))).strftime("%d %b %Y")
        else:
            stockout_label = "> 90 days"

        rows.append(
            {
                "product": product,
                "stock": product.quantity_in_stock,
                "avg_daily": rate,
                "projected": projected,
                "projected_low": fc["low"],
                "projected_high": fc["high"],
                "shortfall": shortfall,
                "cover_days": cover_days,
                "stockout_label": stockout_label,
                "risk": risk,
                "reorder": reorder,
                "method": fc["method"],
                "method_label": fc["method_label"],
                "confidence": confidence,
            }
        )

    rows.sort(
        key=lambda row: (
            row["cover_days"] is None,
            row["cover_days"] if row["cover_days"] is not None else 0,
        )
    )
    return rows


def needs_attention(row: dict) -> bool:
    """True when a product needs reordering."""
    return row["reorder"] > 0


def forecast_trend_chart(
    db: Session,
    business_id: int,
    *,
    product_id: int | None = None,
    horizon_days: int = HORIZON_DAYS,
) -> str:
    """Plotly JSON: past 14-30 days actual daily units + dashed forecast with shaded range."""
    import plotly.graph_objects as go

    sale_days, earliest, _ = _daily_units_by_product(db, business_id)
    today = date.today()
    history_days = (today - earliest).days + 1 if earliest is not None else 14
    past_days = min(30, max(14, history_days))
    past_start = today - timedelta(days=past_days - 1)

    past_x = [(past_start + timedelta(days=i)).isoformat() for i in range(past_days)]
    if product_id:
        prod_sales = sale_days.get(product_id, {})
        past_y = [prod_sales.get(d, 0) for d in past_x]
        full_series = _window_series(prod_sales, earliest, today)
        product_obj = db.scalar(
            select(Product).where(Product.id == product_id, Product.business_id == business_id)
        )
        current_stock = product_obj.quantity_in_stock if product_obj else None
    else:
        combined: dict[str, int] = {}
        for p_days in sale_days.values():
            for d_str, qty in p_days.items():
                combined[d_str] = combined.get(d_str, 0) + qty
        past_y = [combined.get(d, 0) for d in past_x]
        full_series = _window_series(combined, earliest, today)
        current_stock = None

    fc = ml.forecast_series(full_series, horizon_days)
    daily_mid = fc["rate"]
    capped = ml.cap_outliers(full_series)
    std = float(ml.np.std(capped)) if len(capped) >= 2 else 0.0
    daily_low = max(0.0, daily_mid - 0.5 * std)
    daily_high = daily_mid + 0.5 * std

    future_x = [(today + timedelta(days=i)).isoformat() for i in range(0, horizon_days + 1)]
    anchor_y = float(past_y[-1]) if past_y else 0.0
    # Smoothly ramp from Today's level to the smoothed daily forecast rate.
    future_mid = [anchor_y] + [
        round(anchor_y + (daily_mid - anchor_y) * (1.0 - (0.35 ** step)), 2)
        for step in range(1, horizon_days + 1)
    ]
    future_low = [anchor_y] + [
        round(max(0.0, anchor_y + (daily_low - anchor_y) * (1.0 - (0.35 ** step))), 2)
        for step in range(1, horizon_days + 1)
    ]
    future_high = [anchor_y] + [
        round(anchor_y + (daily_high - anchor_y) * (1.0 - (0.35 ** step)), 2)
        for step in range(1, horizon_days + 1)
    ]

    figure = go.Figure()
    figure.add_trace(
        go.Bar(
            x=past_x,
            y=past_y,
            name="Daily sales",
            marker_color="#142e23",
            hovertemplate="<b>%{x|%b %d}</b><br>Sold: %{y} units<extra></extra>",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=future_x + future_x[::-1],
            y=future_high + future_low[::-1],
            fill="toself",
            fillcolor="rgba(220, 98, 60, 0.14)",
            line={"color": "rgba(0,0,0,0)"},
            hoverinfo="skip",
            name="Forecast range",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=future_x,
            y=future_mid,
            mode="lines+markers",
            name="Projected daily demand",
            line={"color": "#dc623c", "width": 2, "dash": "dot", "shape": "spline"},
            marker={"color": "#dc623c", "size": 5},
            hovertemplate="<b>%{x|%b %d}</b><br>Projected: %{y:.1f} units/day<extra></extra>",
        )
    )

    shapes = [
        {
            "type": "line",
            "x0": today.isoformat(),
            "x1": today.isoformat(),
            "y0": 0,
            "y1": 1,
            "xref": "x",
            "yref": "paper",
            "line": {"color": "#66706a", "width": 1.3, "dash": "dot"},
        }
    ]
    annotations = [
        {
            "x": today.isoformat(),
            "y": 1,
            "xref": "x",
            "yref": "paper",
            "text": f"Today ({today.strftime('%b %d')})",
            "showarrow": False,
            "yanchor": "bottom",
            "font": {"color": "#1B2B24", "size": 12},
        }
    ]
    if current_stock is not None:
        figure.add_trace(
            go.Scatter(
                x=[past_x[0], future_x[-1]],
                y=[current_stock, current_stock],
                mode="lines",
                name=f"Current stock ({current_stock} unit{'s' if current_stock != 1 else ''})",
                line={"color": "#b7aa74", "width": 1.5, "dash": "dash"},
                hoverinfo="skip",
            )
        )

    peak_y = max([max(past_y, default=0), daily_high, float(current_stock or 0)], default=0.0)
    y_cap = max(10.0, peak_y * 1.25) if peak_y > 0 else 10.0

    figure.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#66706a", "size": 12},
        margin={"l": 44, "r": 16, "t": 36, "b": 36},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.06, "x": 0, "font": {"size": 12}},
        shapes=shapes,
        annotations=annotations,
        hoverlabel={"bgcolor": "#142e23", "font": {"color": "#ffffff", "size": 12}},
    )
    figure.update_xaxes(
        gridcolor="rgba(41, 37, 36, 0.08)",
        color="#66706a",
        tickformat="%b %d",
        tickfont={"size": 12},
    )
    figure.update_yaxes(
        gridcolor="rgba(41, 37, 36, 0.08)",
        color="#66706a",
        tickfont={"size": 12},
        range=[0, y_cap],
    )
    return figure.to_json()
