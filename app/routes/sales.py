"""Sale recording and history routes."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..services import product_service, sale_service
from ..services.sale_service import SaleError
from ..templating import render

router = APIRouter(prefix="/sales")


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


@router.get("")
async def list_page(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    return render(
        request,
        "sales/list.html",
        user=user,
        business=business,
        sales=sale_service.list_sales(db, business.id),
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
