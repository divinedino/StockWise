"""Sale recording and history routes."""

import csv
import io
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business, require_csrf
from ..services import product_service, sale_service
from ..services.sale_service import SaleError
from ..templating import render

router = APIRouter(prefix="/sales", dependencies=[Depends(require_csrf)])


def _flash(request: Request, message: str) -> None:
    request.session["flash"] = message


def _pair_lines(product_ids: list[str], quantities: list[str]) -> list[tuple[int, int]]:
    """Zip the parallel form arrays into (product_id, quantity) pairs."""
    lines = []
    for raw_pid, raw_qty in zip(product_ids, quantities):
        try:
            lines.append((int(raw_pid), int(raw_qty)))
        except (TypeError, ValueError):
            continue  # malformed rows are skipped; empties never reach int()
    return lines


def _parse_date(raw: str) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _filter_sales(
    sales,
    *,
    q: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
    sort: str = "newest",
):
    q_lower = q.strip().lower()
    filtered = []
    for sale in sales:
        s_date = sale.created_at.date()
        if date_from and s_date < date_from:
            continue
        if date_to and s_date > date_to:
            continue
        if q_lower:
            id_match = q_lower in f"#{sale.id}" or q_lower == str(sale.id)
            date_match = q_lower in sale.created_at.strftime("%d %b %Y").lower()
            item_match = any(
                item.product and q_lower in item.product.name.lower()
                for item in sale.items
            )
            if not (id_match or date_match or item_match):
                continue
        filtered.append(sale)

    if sort == "oldest":
        filtered.sort(key=lambda s: (s.created_at, s.id))
    elif sort == "highest":
        filtered.sort(key=lambda s: (s.total_amount, s.id), reverse=True)
    elif sort == "lowest":
        filtered.sort(key=lambda s: (s.total_amount, s.id))
    return filtered


def _week_revenue_trend(sales) -> dict[str, str]:
    today = date.today()
    this_week_start = today - timedelta(days=6)
    prev_week_start = today - timedelta(days=13)
    prev_week_end = today - timedelta(days=7)

    this_week = sum(
        (float(s.total_amount) for s in sales if s.created_at.date() >= this_week_start),
        0.0,
    )
    prev_week = sum(
        (
            float(s.total_amount)
            for s in sales
            if prev_week_start <= s.created_at.date() <= prev_week_end
        ),
        0.0,
    )
    if prev_week > 0:
        pct = round(((this_week - prev_week) / prev_week) * 100)
        if pct > 0:
            return {"text": f"+{pct}% vs last week", "tone": "up"}
        if pct < 0:
            return {"text": f"{pct}% vs last week", "tone": "down"}
        return {"text": "0% vs last week", "tone": "flat"}
    return {"text": "All-time total", "tone": "flat"}


@router.get("")
async def list_page(
    request: Request,
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    sort: str = "newest",
    page: int = 1,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    valid_sort = sort if sort in ("newest", "oldest", "highest", "lowest") else "newest"
    all_sales = sale_service.list_sales(db, business.id, limit=1000)
    filtered = _filter_sales(
        all_sales,
        q=q,
        date_from=_parse_date(date_from),
        date_to=_parse_date(date_to),
        sort=valid_sort,
    )

    total_sales = len(filtered)
    total_revenue = sum((s.total_amount for s in filtered), Decimal("0.00"))
    total_units_sold = sum(item.quantity for s in filtered for item in s.items)
    avg_units_per_sale = round(total_units_sold / total_sales, 1) if total_sales > 0 else 0.0
    avg_order_value = (total_revenue / total_sales) if total_sales > 0 else Decimal("0.00")

    per_page = 15
    total_pages = max(1, (total_sales + per_page - 1) // per_page)
    current_page = max(1, min(page, total_pages))
    start_offset = (current_page - 1) * per_page
    page_sales = filtered[start_offset : start_offset + per_page]

    return render(
        request,
        "sales/list.html",
        user=user,
        business=business,
        sales=page_sales,
        q=q,
        date_from=date_from,
        date_to=date_to,
        sort=valid_sort,
        page=current_page,
        total_pages=total_pages,
        total_sales=total_sales,
        start_idx=(start_offset + 1) if total_sales > 0 else 0,
        end_idx=min(start_offset + len(page_sales), total_sales),
        total_revenue=total_revenue,
        total_units_sold=total_units_sold,
        avg_units_per_sale=avg_units_per_sale,
        avg_order_value=avg_order_value,
        revenue_trend=_week_revenue_trend(all_sales),
    )


@router.get("/export")
async def export_csv(
    request: Request,
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    sort: str = "newest",
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    all_sales = sale_service.list_sales(db, business.id, limit=1000)
    filtered = _filter_sales(
        all_sales,
        q=q,
        date_from=_parse_date(date_from),
        date_to=_parse_date(date_to),
        sort=sort if sort in ("newest", "oldest", "highest", "lowest") else "newest",
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["sale_id", "timestamp", "items", "units_sold", "total_amount"])
    for sale in filtered:
        summary = "; ".join(
            f"{item.product.name} x{item.quantity}" if item.product else f"#{item.product_id} x{item.quantity}"
            for item in sale.items
        )
        units = sum(item.quantity for item in sale.items)
        writer.writerow([
            sale.id,
            sale.created_at.strftime("%Y-%m-%d %H:%M"),
            summary,
            units,
            f"{sale.total_amount:.2f}",
        ])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sales.csv"'},
    )


@router.get("/new")
async def record_page(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    return render(
        request,
        "sales/new.html",
        user=user,
        business=business,
        products=product_service.list_products(db, business.id),
    )


@router.post("/new")
async def record(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    # Repeated form fields (one product_id/quantity pair per line) are read
    # straight from the form body; list-typed Form parameters proved fragile
    # across FastAPI/python-multipart versions.
    form = await request.form()
    product_ids = list(form.getlist("product_id"))
    quantities = list(form.getlist("quantity"))

    lines = [
        (pid, qty)
        for pid, qty in _pair_lines(product_ids, quantities)
        if pid != 0 and qty != 0  # untouched template rows submit 0/0
    ]
    try:
        sale = sale_service.record_sale(db, business.id, lines)
    except SaleError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/sales/new", status_code=303)

    _flash(request, f"Sale #{sale.id} recorded ({sale.total_amount:.2f} {business.currency}).")
    return RedirectResponse(f"/sales/{sale.id}", status_code=303)


@router.get("/{sale_id}")
async def detail_page(
    request: Request,
    sale_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    sale = sale_service.get_sale(db, business.id, sale_id)
    if sale is None:
        _flash(request, "Sale not found.")
        return RedirectResponse("/sales", status_code=303)
    return render(
        request,
        "sales/detail.html",
        user=user,
        business=business,
        sale=sale,
        items=sale.items,
    )
