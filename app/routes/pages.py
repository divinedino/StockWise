"""Public and dashboard pages."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..services import category_service, movement_service, product_service, sale_service
from ..templating import render

router = APIRouter()


@router.get("/")
async def index(request: Request, user=Depends(get_current_user)):
    if user is not None:
        return RedirectResponse("/dashboard", status_code=303)
    return render(request, "index.html")


@router.get("/dashboard")
async def dashboard(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    return render(
        request,
        "dashboard.html",
        user=user,
        business=business,
        category_count=category_service.count_categories(db, business.id),
        product_count=product_service.count_products(db, business.id),
        low_stock_count=product_service.count_low_stock(db, business.id),
        sales_today=sale_service.sales_today_count(db, business.id),
        revenue_today=f"{sale_service.revenue_today(db, business.id):,.2f}",
        low_stock_items=product_service.low_stock_products(db, business.id),
        recent_movements=movement_service.list_recent(db, business.id, limit=6),
    )
