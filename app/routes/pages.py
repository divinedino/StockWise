"""Public and dashboard pages."""

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_csrf, resolve_active_business
from ..models.product import Product
from ..services import category_service, demo_service, movement_service, product_service, report_service, sale_service
from ..templating import render

router = APIRouter()


def _compare_to_yesterday(today_val: float, yesterday_val: float, *, unit: str = "vs yesterday") -> dict[str, str]:
    """Build a concise trend badge payload comparing today against yesterday."""
    if yesterday_val > 0:
        pct = round(((today_val - yesterday_val) / yesterday_val) * 100)
        if pct > 0:
            return {"text": f"↑ +{pct}% {unit}", "tone": "up"}
        if pct < 0:
            return {"text": f"↓ {pct}% {unit}", "tone": "down"}
        return {"text": f"0% {unit}", "tone": "flat"}
    if today_val > 0:
        return {"text": "↑ New today", "tone": "up"}
    return {"text": "No sales yet", "tone": "flat"}


@router.get("/")
async def index(request: Request, home: int = 0, user=Depends(get_current_user)):
    if user is not None and not home:
        return RedirectResponse("/dashboard", status_code=303)
    return render(request, "index.html", current_year=date.today().year)


@router.post("/demo", dependencies=[Depends(require_csrf)])
async def start_demo(request: Request, db: Session = Depends(get_db)):
    user, business = demo_service.reset_demo_store(db)
    request.session.clear()
    request.session.update(
        {
            "user_id": user.id,
            "business_id": business.id,
            "role": "owner",
            "demo_mode": True,
        }
    )
    return RedirectResponse("/dashboard", status_code=303)


@router.get("/dashboard")
async def dashboard(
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

    category_count = category_service.count_categories(db, business.id)
    product_count = product_service.count_products(db, business.id)
    low_stock_count = product_service.count_low_stock(db, business.id)
    out_of_stock_count = product_service.count_out_of_stock(db, business.id)
    low_stock_items = product_service.restock_candidates(db, business.id)
    healthy_count = max(0, product_count - low_stock_count)
    stock_health_pct = round((healthy_count / product_count) * 100) if product_count > 0 else 100

    stock_totals = db.execute(
        select(
            func.coalesce(func.sum(Product.quantity_in_stock), 0),
            func.coalesce(func.sum(Product.quantity_in_stock * Product.unit_price), 0),
            func.count(func.distinct(Product.category_id)),
        ).where(Product.business_id == business.id)
    ).one()
    total_stock_units = int(stock_totals[0] or 0)
    inventory_value = f"{float(stock_totals[1] or 0):,.2f}"
    categories_used_count = int(stock_totals[2] or 0)
    avg_stock_per_sku = round(total_stock_units / product_count, 1) if product_count > 0 else 0.0
    restock_units_needed = product_service.restock_deficit(db, business.id)

    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    products_added_week = (
        db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.business_id == business.id, Product.created_at >= week_ago)
        )
        or 0
    )

    yesterday = date.today() - timedelta(days=1)
    revenue_today_val = sale_service.revenue_today(db, business.id)
    revenue_yesterday_val = sale_service.revenue_on_date(db, business.id, yesterday)
    sales_today_val = sale_service.sales_today_count(db, business.id)
    sales_yesterday_val = sale_service.sales_on_date_count(db, business.id, yesterday)

    top_products = report_service.top_products_with_ids(db, business.id, limit=4)
    top_product_max_rev = float(top_products[0][3]) if top_products else 0.0
    has_period_sales = report_service.has_sales_in_period(db, business.id, days=days)

    return render(
        request,
        "dashboard.html",
        user=user,
        business=business,
        days=days,
        category_count=category_count,
        categories_used_count=categories_used_count,
        product_count=product_count,
        low_stock_count=low_stock_count,
        out_of_stock_count=out_of_stock_count,
        healthy_count=healthy_count,
        stock_health_pct=stock_health_pct,
        total_stock_units=total_stock_units,
        inventory_value=inventory_value,
        avg_stock_per_sku=avg_stock_per_sku,
        restock_units_needed=restock_units_needed,
        sales_today=sales_today_val,
        revenue_today=f"{revenue_today_val:,.2f}",
        revenue_trend=_compare_to_yesterday(float(revenue_today_val), float(revenue_yesterday_val)),
        sales_trend=_compare_to_yesterday(float(sales_today_val), float(sales_yesterday_val)),
        products_trend={
            "text": f"↑ +{products_added_week} this week" if products_added_week > 0 else "0 added this week",
            "tone": "up" if products_added_week > 0 else "flat",
        },
        low_stock_trend={
            "text": f"{out_of_stock_count} out of stock" if out_of_stock_count > 0 else "None out of stock",
            "tone": "down" if out_of_stock_count > 0 else "up",
        },
        categories_trend={
            "text": f"{categories_used_count} of {category_count} in use" if category_count > 0 else "No categories yet",
            "tone": "up" if categories_used_count > 0 else "flat",
        },
        low_stock_items=low_stock_items,
        recent_movements=movement_service.list_recent(db, business.id, limit=5),
        top_products=top_products,
        top_product_max_rev=top_product_max_rev,
        has_period_sales=has_period_sales,
        revenue_chart=report_service.revenue_trend_chart(
            db, business.id, days=days, currency_symbol=currency_sym
        ) if has_period_sales else "",
    )
