"""Demand forecasting routes."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..services import forecast_service
from ..templating import render

router = APIRouter()


@router.get("/forecast")
async def forecast_page(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    rows = forecast_service.recommendations(db, business.id)
    return render(
        request,
        "forecast/index.html",
        user=user,
        business=business,
        rows=rows,
        horizon=forecast_service.HORIZON_DAYS,
        attention=[row for row in rows if forecast_service.needs_attention(row)],
    )
