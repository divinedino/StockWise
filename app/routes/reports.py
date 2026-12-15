"""Analytics routes."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..services import report_service
from ..templating import render

router = APIRouter()


@router.get("/reports")
async def reports_page(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    return render(
        request,
        "reports/index.html",
        user=user,
        business=business,
        revenue_chart=report_service.revenue_trend_chart(db, business.id),
        top_products_chart=report_service.top_products_chart(db, business.id),
        category_chart=report_service.category_revenue_chart(db, business.id),
        top_products=report_service.top_products(db, business.id),
    )
