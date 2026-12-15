"""Category CRUD routes."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..schemas.category import CategoryData
from ..services import category_service
from ..services.category_service import CategoryError
from ..templating import render

router = APIRouter(prefix="/categories")


def _flash(request: Request, message: str) -> None:
    request.session["flash"] = message


def _validated(name: str, description: str) -> tuple[str, str | None] | None:
    """Return (name, description) or None when the form payload is invalid."""
    try:
        data = CategoryData(name=name, description=description or None)
    except ValueError:
        return None
    return data.name, data.description


@router.get("")
async def list_page(
    request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    return render(
        request,
        "categories/list.html",
        user=user,
        business=business,
        categories=category_service.list_categories(db, business.id),
    )


@router.post("")
async def create(
    request: Request,
    name: str = Form(""),
    description: str = Form(""),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    validated = _validated(name, description)
    if validated is None:
        _flash(request, "Category name must be 2-100 characters.")
        return RedirectResponse("/categories", status_code=303)

    try:
        category_service.create_category(db, business.id, validated[0], validated[1])
    except CategoryError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/categories", status_code=303)

    _flash(request, f"Category \"{validated[0]}\" created.")
    return RedirectResponse("/categories", status_code=303)


@router.get("/{category_id}/edit")
async def edit_page(
    request: Request,
    category_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    category = category_service.get_category(db, business.id, category_id)
    if category is None:
        _flash(request, "Category not found.")
        return RedirectResponse("/categories", status_code=303)
    return render(
        request,
        "categories/edit.html",
        user=user,
        business=business,
        category=category,
    )


@router.post("/{category_id}/edit")
async def update(
    request: Request,
    category_id: int,
    name: str = Form(""),
    description: str = Form(""),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    validated = _validated(name, description)
    if validated is None:
        _flash(request, "Category name must be 2-100 characters.")
        return RedirectResponse(f"/categories/{category_id}/edit", status_code=303)

    try:
        category_service.update_category(db, business.id, category_id, validated[0], validated[1])
    except CategoryError as exc:
        _flash(request, str(exc))
        return RedirectResponse(f"/categories/{category_id}/edit", status_code=303)

    _flash(request, f"Category \"{validated[0]}\" updated.")
    return RedirectResponse("/categories", status_code=303)


@router.post("/{category_id}/delete")
async def delete(
    request: Request,
    category_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    try:
        category_service.delete_category(db, business.id, category_id)
    except CategoryError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/categories", status_code=303)

    _flash(request, "Category deleted.")
    return RedirectResponse("/categories", status_code=303)
