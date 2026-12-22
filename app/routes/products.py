"""Product routes: CRUD, restock, and CSV import/export."""

import csv
import io
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_csrf, resolve_active_business
from ..models.product import Product
from ..schemas.product import ProductData
from ..services import category_service, product_service
from ..services.product_service import ProductError
from ..templating import render

router = APIRouter(prefix="/products", dependencies=[Depends(require_csrf)])

CSV_COLUMNS = [
    "name",
    "sku",
    "description",
    "category",
    "unit_price",
    "quantity_in_stock",
    "low_stock_threshold",
]
MAX_IMPORT_ROWS = 1000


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


def _csv_response(rows: list[list], filename: str) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for row in rows:
        writer.writerow(row)
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _category_id_by_name(db: Session, business_id: int) -> dict[str, int]:
    return {c.name: c.id for c in category_service.list_categories(db, business_id)}


@router.get("")
async def list_page(
    request: Request,
    q: str = "",
    category: str = "",
    status: str = "",
    sort: str = "name_asc",
    page: int = 1,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    try:
        category_filter = int(category) if category not in ("", "0") else None
    except ValueError:
        category_filter = None

    valid_status = status if status in ("in_stock", "low", "out") else ""
    valid_sort = sort if sort in ("name_asc", "name_desc") else "name_asc"

    all_matching = product_service.list_products(
        db,
        business.id,
        search=q or None,
        category_id=category_filter,
        status=valid_status or None,
        sort=valid_sort,
    )

    per_page = 15
    total_filtered = len(all_matching)
    total_pages = max(1, (total_filtered + per_page - 1) // per_page)
    current_page = max(1, min(page, total_pages))
    start_offset = (current_page - 1) * per_page
    products = all_matching[start_offset : start_offset + per_page]

    product_count = product_service.count_products(db, business.id)
    low_stock_count = product_service.count_low_stock(db, business.id)
    out_of_stock_count = product_service.count_out_of_stock(db, business.id)
    total_stock_units = (
        db.scalar(
            select(func.coalesce(func.sum(Product.quantity_in_stock), 0)).where(
                Product.business_id == business.id
            )
        )
        or 0
    )
    max_stock = max([p.quantity_in_stock for p in products], default=1) or 1
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    products_added_week = (
        db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.business_id == business.id, Product.created_at >= week_ago)
        )
        or 0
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
        status_filter=valid_status,
        sort=valid_sort,
        page=current_page,
        total_pages=total_pages,
        total_filtered=total_filtered,
        start_idx=(start_offset + 1) if total_filtered > 0 else 0,
        end_idx=min(start_offset + len(products), total_filtered),
        product_count=product_count,
        low_stock_count=low_stock_count,
        out_of_stock_count=out_of_stock_count,
        total_stock_units=int(total_stock_units),
        products_added_week=int(products_added_week),
        max_stock=max_stock,
    )


@router.get("/new")
async def new_page(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    return render(
        request,
        "products/new.html",
        user=user,
        business=business,
        categories=category_service.list_categories(db, business.id),
    )


@router.get("/export")
async def export_csv(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    rows = [CSV_COLUMNS]
    for product in product_service.list_products(db, business.id):
        rows.append(
            [
                product.name,
                product.sku or "",
                product.description or "",
                product.category.name if product.category else "",
                f"{product.unit_price:.2f}",
                product.quantity_in_stock,
                product.low_stock_threshold,
            ]
        )
    return _csv_response(rows, "products.csv")


@router.get("/import/template")
async def import_template(
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    rows = [
        CSV_COLUMNS,
        ["Malt 35cl", "MD-001", "Bottle drink", "Beverages", "150.00", "24", "6"],
    ]
    return _csv_response(rows, "products-import-template.csv")


@router.get("/import")
async def import_page(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    return render(
        request,
        "products/import.html",
        user=user,
        business=business,
        columns=CSV_COLUMNS,
        max_rows=MAX_IMPORT_ROWS,
    )


@router.post("/import")
async def import_csv(
    request: Request,
    file: UploadFile = File(None),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    if file is None or not file.filename:
        _flash(request, "Choose a CSV file to import.")
        return RedirectResponse("/products/import", status_code=303)

    raw = (await file.read()).decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(raw))
    if reader.fieldnames is None:
        _flash(request, "The file looks empty.")
        return RedirectResponse("/products/import", status_code=303)

    missing = [column for column in ("name", "unit_price", "quantity_in_stock") if column not in reader.fieldnames]
    if missing:
        _flash(request, f"Missing required column(s): {', '.join(missing)}.")
        return RedirectResponse("/products/import", status_code=303)

    categories_by_name = _category_id_by_name(db, business.id)
    created, errors = 0, []
    for row_number, row in enumerate(reader, start=2):  # header is row 1
        if row_number > MAX_IMPORT_ROWS + 1:
            errors.append(f"Import stopped after {MAX_IMPORT_ROWS} rows.")
            break
        name = (row.get("name") or "").strip()
        if not name:
            errors.append(f"Row {row_number}: blank name skipped.")
            continue
        try:
            category_name = (row.get("category") or "").strip()
            category_id = categories_by_name.get(category_name) if category_name else None
            data = ProductData(
                name=name,
                sku=(row.get("sku") or "").strip() or None,
                description=(row.get("description") or "").strip() or None,
                category_id=category_id,
                unit_price=(row.get("unit_price") or "").strip(),
                quantity_in_stock=(row.get("quantity_in_stock") or "0").strip(),
                low_stock_threshold=(row.get("low_stock_threshold") or "5").strip(),
            )
        except ValueError:
            errors.append(
                f"Row {row_number}: invalid price/quantity/threshold value skipped."
            )
            continue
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
            created += 1
        except ProductError as exc:
            errors.append(f"Row {row_number}: {str(exc)}")

    summary = f"Import finished: {created} product(s) created."
    if errors:
        shown = errors[:5]
        more = f" (+{len(errors) - len(shown)} more)" if len(errors) > len(shown) else ""
        summary += " Issues: " + " | ".join(shown) + more
    _flash(request, summary)
    return RedirectResponse("/products", status_code=303)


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
