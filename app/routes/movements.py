"""Stock movement history routes."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..services import movement_service, product_service
from ..templating import render

router = APIRouter(prefix="/movements")


@router.get("")
async def list_page(
    request: Request,
    product: str = "",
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

    movements = movement_service.list_recent(db, business.id, limit=200)
    if product_id is not None:
        scoped = product_service.get_product(db, business.id, product_id)
        if scoped is None:
            movements = []
        else:
            movements = [m for m in movements if m.product_id == product_id]

    return render(
        request,
        "movements/list.html",
        user=user,
        business=business,
        movements=movements,
        products=product_service.list_products(db, business.id),
        product_filter=product_id or 0,
    )
