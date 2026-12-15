"""Product CRUD routes."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..schemas.product import ProductData
from ..services import category_service, product_service
from ..services.product_service import ProductError
from ..templating import render

router = APIRouter(prefix="/products")


def _flash(request: Request, message: str) -> None:
    request.session["flash"] = message


def _parse_form(
    name: str, sku: str, description: str, category_id: str, unit_price: str,
    quantity_in_stock: str, low_stock_threshold: str,
) -> ProductData | None:
    """Turn raw form strings into ProductData, or None when invalid."""
    try:
        return ProductData(
            name=name,
            sku=sku,
            description=description,
            category_id=int(category_id) if category_id not in ("", None) else None,
            unit_price=unit_price,
            quantity_in_stock=int(quantity_in_stock or 0),
            low_stock_threshold=int(low_stock_threshold or 5),
        )
    except ValueError:
        return None


def _parse_product_id(raw: str) -> int | None:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


@router.get("")
async def list_page(
    request: Request,
    q: str = "",
    category: str = "",
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    category_filter = _parse_product_id(category)
    products = product_service.list_products(
        db, business.id, search=q or None, category_id=category_filter
    )
    return render(
        request,
        "products/list.html",
        user=user,
        business=business,
        products=products,
        categories=category_service.list_categories(db, business.id),
        q=q,
        category_filter=category_filter or 0,
    )


@router.post("")
async def create(
    request: Request,
    name: str = Form(""),
    sku: str = Form(""),
    description: str = Form(""),
    category_id: str = Form(""),
    unit_price: str = Form(""),
    quantity_in_stock: str = Form("0"),
    low_stock_threshold: str = Form("5"),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    data = _parse_form(
        name, sku, description, category_id, unit_price, quantity_in_stock, low_stock_threshold
    )
    if data is None:
        _flash(request, "Check the form: name is required, price must be above zero, quantities cannot be negative.")
        return RedirectResponse("/products", status_code=303)

    try:
        product_service.create_product(
            db,
            business.id,
            name=data.name,
            sku=data.sku,
            description=data.description,
            category_id=data.category_id,
            unit_price=data.unit_price,
            quantity_in_stock=data.quantity_in_stock,
            low_stock_threshold=data.low_stock_threshold,
        )
    except ProductError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/products", status_code=303)

    _flash(request, f"Product \"{data.name}\" created.")
    return RedirectResponse("/products", status_code=303)


@router.get("/{product_id}/edit")
async def edit_page(
    request: Request,
    product_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    product = product_service.get_product(db, business.id, product_id)
    if product is None:
        _flash(request, "Product not found.")
        return RedirectResponse("/products", status_code=303)
    return render(
        request,
        "products/edit.html",
        user=user,
        business=business,
        product=product,
        categories=category_service.list_categories(db, business.id),
    )


@router.post("/{product_id}/edit")
async def update(
    request: Request,
    product_id: int,
    name: str = Form(""),
    sku: str = Form(""),
    description: str = Form(""),
    category_id: str = Form(""),
    unit_price: str = Form(""),
    quantity_in_stock: str = Form("0"),
    low_stock_threshold: str = Form("5"),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    data = _parse_form(
        name, sku, description, category_id, unit_price, quantity_in_stock, low_stock_threshold
    )
    if data is None:
        _flash(request, "Check the form: name is required, price must be above zero, quantities cannot be negative.")
        return RedirectResponse(f"/products/{product_id}/edit", status_code=303)

    try:
        product_service.update_product(
            db,
            business.id,
            product_id,
            name=data.name,
            sku=data.sku,
            description=data.description,
            category_id=data.category_id,
            unit_price=data.unit_price,
            quantity_in_stock=data.quantity_in_stock,
            low_stock_threshold=data.low_stock_threshold,
        )
    except ProductError as exc:
        _flash(request, str(exc))
        return RedirectResponse(f"/products/{product_id}/edit", status_code=303)

    _flash(request, f"Product \"{data.name}\" updated.")
    return RedirectResponse("/products", status_code=303)


@router.post("/{product_id}/restock")
async def restock(
    request: Request,
    product_id: int,
    quantity: str = Form(""),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    try:
        added = int(quantity)
    except ValueError:
        added = 0
    try:
        product = product_service.restock_product(db, business.id, product_id, added)
    except ProductError as exc:
        _flash(request, str(exc))
        return RedirectResponse(request.headers.get("referer") or "/products", status_code=303)

    _flash(request, f"Restocked \"{product.name}\": +{added} units.")
    return RedirectResponse(request.headers.get("referer") or "/products", status_code=303)


@router.post("/{product_id}/delete")
async def delete(
    request: Request,
    product_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    try:
        product_service.delete_product(db, business.id, product_id)
    except ProductError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/products", status_code=303)

    _flash(request, "Product deleted.")
    return RedirectResponse("/products", status_code=303)
