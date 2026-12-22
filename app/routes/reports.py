"""Analytics routes."""

import csv
import io
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..services import report_service, sale_service
from ..templating import render

router = APIRouter()


def _range_label(days: int) -> str:
    end = date.today()
    start = end - timedelta(days=days - 1)
    return f"{start.strftime('%b %d')} - {end.strftime('%b %d, %Y')}"


@router.get("/reports")
async def reports_page(
    request: Request,
    days: int = 30,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if days not in (7, 30, 90, 365):
        days = 30

    business = resolve_active_business(db, user, request.session.get("business_id"))
    currency_sym = "₦" if business.currency == "NGN" else f"{business.currency} "

    summary = report_service.period_summary(db, business.id, days=days)
    recent_sales = sale_service.list_sales(db, business.id, limit=10)

    return render(
        request,
        "reports/index.html",
        user=user,
        business=business,
        days=days,
        range_label=_range_label(days),
        summary=summary,
        recent_sales=recent_sales,
        revenue_chart=report_service.revenue_trend_chart(
            db, business.id, days=days, currency_symbol=currency_sym
        ),
        top_products_chart=report_service.top_products_chart(
            db, business.id, days=days, currency_symbol=currency_sym
        ),
        category_chart=report_service.category_revenue_chart(
            db, business.id, days=days, currency_symbol=currency_sym
        ),
    )


@router.get("/reports/export")
async def export_csv(
    request: Request,
    days: int = 30,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if days not in (7, 30, 90, 365):
        days = 30

    business = resolve_active_business(db, user, request.session.get("business_id"))
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["product", "units_sold", "revenue"])
    for _, name, units, revenue in report_service.top_products_with_ids(db, business.id, limit=100, days=days):
        writer.writerow([name, units, f"{revenue:.2f}"])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="reports-{days}d.csv"'},
    )
