"""Stock movement history routes."""

import csv
import io
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..services import movement_service, product_service
from ..templating import render

router = APIRouter(prefix="/movements")

VALID_REASONS = ("sale", "restock", "adjustment", "initial")


def _parse_date(raw: str) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _build_activity_rows(
    db: Session,
    business_id: int,
    *,
    product_id: int | None = None,
    reason: str = "",
    q: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict]:
    """Compute exact stock_after per product, then apply filters."""
    all_products = product_service.list_products(db, business_id)
    running_stock = {p.id: p.quantity_in_stock for p in all_products}

    all_movements = movement_service.list_recent(db, business_id, limit=1000)
    enriched: list[dict] = []
    for m in all_movements:
        stock_after = running_stock.get(m.product_id)
        if m.product_id in running_stock:
            running_stock[m.product_id] -= m.quantity_delta
        enriched.append({"movement": m, "stock_after": stock_after})

    q_lower = q.strip().lower()
    filtered: list[dict] = []
    for item in enriched:
        m = item["movement"]
        if product_id is not None and m.product_id != product_id:
            continue
        if reason and m.reason != reason:
            continue
        m_date = m.created_at.date()
        if date_from and m_date < date_from:
            continue
        if date_to and m_date > date_to:
            continue
        if q_lower:
            ref_text = f"sale #{m.reference_id}" if m.reason == "sale" and m.reference_id else ""
            prod_name = m.product.name.lower() if m.product else ""
            if q_lower not in ref_text and q_lower not in prod_name and q_lower not in m.reason:
                continue
        filtered.append(item)
    return filtered


def _date_label(d: date) -> str:
    today = date.today()
    if d == today:
        return "Today"
    if d == today - timedelta(days=1):
        return "Yesterday"
    return d.strftime("%d %b %Y")


@router.get("")
async def list_page(
    request: Request,
    product: str = "",
    reason: str = "",
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    page: int = 1,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    try:
        product_id = int(product) if product not in ("", "0") else None
    except ValueError:
        product_id = None

    valid_reason = reason if reason in VALID_REASONS else ""
    d_from = _parse_date(date_from)
    d_to = _parse_date(date_to)

    filtered = _build_activity_rows(
        db,
        business.id,
        product_id=product_id,
        reason=valid_reason,
        q=q,
        date_from=d_from,
        date_to=d_to,
    )

    total_movements = len(filtered)
    units_added = sum(i["movement"].quantity_delta for i in filtered if i["movement"].quantity_delta > 0)
    units_removed = sum(-i["movement"].quantity_delta for i in filtered if i["movement"].quantity_delta < 0)
    net_change = units_added - units_removed

    per_page = 20
    total_pages = max(1, (total_movements + per_page - 1) // per_page)
    current_page = max(1, min(page, total_pages))
    start_offset = (current_page - 1) * per_page
    page_items = filtered[start_offset : start_offset + per_page]

    groups: list[dict] = []
    for item in page_items:
        label = _date_label(item["movement"].created_at.date())
        if not groups or groups[-1]["label"] != label:
            groups.append({"label": label, "entries": []})
        groups[-1]["entries"].append(item)

    return render(
        request,
        "movements/list.html",
        user=user,
        business=business,
        movements=[i["movement"] for i in page_items],
        groups=groups,
        products=product_service.list_products(db, business.id),
        product_filter=product_id or 0,
        reason_filter=valid_reason,
        q=q,
        date_from=date_from,
        date_to=date_to,
        page=current_page,
        total_pages=total_pages,
        total_movements=total_movements,
        start_idx=(start_offset + 1) if total_movements > 0 else 0,
        end_idx=min(start_offset + len(page_items), total_movements),
        units_added=units_added,
        units_removed=units_removed,
        net_change=net_change,
    )


@router.get("/export")
async def export_csv(
    request: Request,
    product: str = "",
    reason: str = "",
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    try:
        product_id = int(product) if product not in ("", "0") else None
    except ValueError:
        product_id = None

    filtered = _build_activity_rows(
        db,
        business.id,
        product_id=product_id,
        reason=reason if reason in VALID_REASONS else "",
        q=q,
        date_from=_parse_date(date_from),
        date_to=_parse_date(date_to),
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["timestamp", "product", "reason", "change", "stock_after", "reference"])
    for item in filtered:
        m = item["movement"]
        ref = f"Sale #{m.reference_id}" if m.reason == "sale" and m.reference_id else ""
        writer.writerow([
            m.created_at.strftime("%Y-%m-%d %H:%M"),
            m.product.name if m.product else "",
            m.reason,
            m.quantity_delta,
            item["stock_after"] if item["stock_after"] is not None else "",
            ref,
        ])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="stock-activity.csv"'},
    )
