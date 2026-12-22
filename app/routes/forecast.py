"""Demand forecasting routes."""

import csv
import io

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_csrf, resolve_active_business
from ..services import forecast_service, product_service
from ..templating import render

router = APIRouter(dependencies=[Depends(require_csrf)])


def _settings_from_session(request: Request) -> tuple[int, int]:
    try:
        lead_time = max(0, min(60, int(request.session.get("forecast_lead_time", forecast_service.DEFAULT_LEAD_TIME_DAYS))))
    except (TypeError, ValueError):
        lead_time = forecast_service.DEFAULT_LEAD_TIME_DAYS
    try:
        safety_stock = max(0, min(1000, int(request.session.get("forecast_safety_stock", forecast_service.DEFAULT_SAFETY_STOCK))))
    except (TypeError, ValueError):
        safety_stock = forecast_service.DEFAULT_SAFETY_STOCK
    return lead_time, safety_stock


@router.get("/forecast")
async def forecast_page(
    request: Request,
    horizon: int = 7,
    product: str = "0",
    q: str = "",
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if horizon not in (7, 14, 30):
        horizon = forecast_service.HORIZON_DAYS

    business = resolve_active_business(db, user, request.session.get("business_id"))
    lead_time, safety_stock = _settings_from_session(request)

    try:
        selected_product_id = int(product) if product not in ("", "0") else 0
    except ValueError:
        selected_product_id = 0

    all_rows = forecast_service.recommendations(
        db,
        business.id,
        horizon_days=horizon,
        lead_time_days=lead_time,
        safety_stock=safety_stock,
    )
    filtered_rows = (
        [r for r in all_rows if q.strip().lower() in r["product"].name.lower()]
        if q.strip()
        else all_rows
    )
    attention = [row for row in all_rows if forecast_service.needs_attention(row)]
    stats = forecast_service.history_stats(db, business.id)

    at_risk_count = sum(1 for r in all_rows if r["risk"] in ("Reorder", "Watch"))
    total_projected = sum(r["projected"] for r in all_rows)
    top_projected = sorted(
        [r for r in all_rows if r["projected"] > 0],
        key=lambda r: r["projected"],
        reverse=True,
    )[:2]
    projected_breakdown = " · ".join(f"{r['projected']} {r['product'].name}" for r in top_projected)
    cover_values = [r["cover_days"] for r in all_rows if r["cover_days"] is not None]
    avg_cover = round(sum(cover_values) / len(cover_values), 1) if cover_values else None
    total_reorder = sum(r["reorder"] for r in all_rows)

    return render(
        request,
        "forecast/index.html",
        user=user,
        business=business,
        rows=filtered_rows,
        all_products=product_service.list_products(db, business.id),
        selected_product_id=selected_product_id,
        q=q,
        horizon=horizon,
        lead_time=lead_time,
        safety_stock=safety_stock,
        attention=attention,
        stats=stats,
        at_risk_count=at_risk_count,
        total_projected=total_projected,
        projected_breakdown=projected_breakdown,
        avg_cover=avg_cover,
        total_reorder=total_reorder,
        trend_chart=forecast_service.forecast_trend_chart(
            db,
            business.id,
            product_id=selected_product_id or None,
            horizon_days=horizon,
        ),
    )


@router.post("/forecast/settings")
async def update_settings(
    request: Request,
    lead_time: str = Form("3"),
    safety_stock: str = Form("2"),
    horizon: str = Form("7"),
    user=Depends(get_current_user),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    try:
        lt = max(0, min(60, int(lead_time)))
    except ValueError:
        lt = forecast_service.DEFAULT_LEAD_TIME_DAYS
    try:
        ss = max(0, min(1000, int(safety_stock)))
    except ValueError:
        ss = forecast_service.DEFAULT_SAFETY_STOCK
    try:
        h = int(horizon)
        if h not in (7, 14, 30):
            h = 7
    except ValueError:
        h = 7

    request.session["forecast_lead_time"] = lt
    request.session["forecast_safety_stock"] = ss
    request.session["flash"] = f"Forecast settings updated (lead time: {lt}d, safety stock: {ss})."
    return RedirectResponse(f"/forecast?horizon={h}", status_code=303)


@router.get("/forecast/export")
async def export_csv(
    request: Request,
    horizon: int = 7,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if horizon not in (7, 14, 30):
        horizon = forecast_service.HORIZON_DAYS

    business = resolve_active_business(db, user, request.session.get("business_id"))
    lead_time, safety_stock = _settings_from_session(request)
    rows = forecast_service.recommendations(
        db,
        business.id,
        horizon_days=horizon,
        lead_time_days=lead_time,
        safety_stock=safety_stock,
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "product",
        "current_stock",
        "projected_demand",
        "range_low",
        "range_high",
        "days_of_cover",
        "stockout_date",
        "risk",
        "suggested_reorder",
        "method",
        "confidence",
    ])
    for r in rows:
        writer.writerow([
            r["product"].name,
            r["stock"],
            r["projected"],
            r["projected_low"],
            r["projected_high"],
            f"{r['cover_days']:.1f}" if r["cover_days"] is not None else "",
            r["stockout_label"],
            r["risk"],
            r["reorder"],
            r["method_label"],
            r["confidence"],
        ])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="demand-forecast-{horizon}d.csv"'},
    )
