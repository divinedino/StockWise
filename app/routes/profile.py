"""User profile routes: personal info, avatar, password, store settings, and preferences."""

import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_csrf, resolve_active_business
from ..models import Business, Membership, Product, Sale, StockMovement, User
from ..security import hash_password, verify_password
from ..services import membership_service
from ..services.membership_service import MembershipError
from ..templating import render

router = APIRouter(prefix="/profile", dependencies=[Depends(require_csrf)])

_AVATAR_DIR = Path(__file__).resolve().parent.parent / "static" / "uploads" / "avatars"
_ALLOWED_EXTS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_MAX_AVATAR_BYTES = 2 * 1024 * 1024  # 2 MB
_ALLOWED_CURRENCIES = ("NGN", "USD", "GBP", "EUR")


def _flash(request: Request, message: str) -> None:
    request.session["flash"] = message


def _delete_local_avatar(avatar_url: str | None) -> None:
    if not avatar_url or not avatar_url.startswith("/static/uploads/avatars/"):
        return
    filename = avatar_url.rsplit("/", 1)[-1]
    target = _AVATAR_DIR / filename
    if target.is_file():
        target.unlink()


@router.get("")
async def profile_page(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    role = membership_service.role_in_business(db, user.id, business.id) or "member"

    workspaces = db.execute(
        select(Membership, Business)
        .join(Business, Business.id == Membership.business_id)
        .where(Membership.user_id == user.id)
        .order_by(Business.name)
    ).all()

    product_count = int(
        db.scalar(select(func.count()).select_from(Product).where(Product.business_id == business.id))
        or 0
    )
    sale_count = int(
        db.scalar(select(func.count()).select_from(Sale).where(Sale.business_id == business.id))
        or 0
    )
    movement_count = int(
        db.scalar(
            select(func.count()).select_from(StockMovement).where(StockMovement.business_id == business.id)
        )
        or 0
    )
    default_days = request.session.get("default_days", 30)

    return render(
        request,
        "profile/index.html",
        user=user,
        business=business,
        role=role,
        workspaces=workspaces,
        currencies=_ALLOWED_CURRENCIES,
        default_days=default_days,
        product_count=product_count,
        sale_count=sale_count,
        movement_count=movement_count,
    )


@router.post("")
async def update_info(
    request: Request,
    full_name: str = Form(""),
    email: str = Form(""),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)

    clean_name = full_name.strip()
    clean_email = email.strip().lower()
    if len(clean_name) < 2 or len(clean_name) > 255:
        _flash(request, "Full name must be 2–255 characters.")
        return RedirectResponse("/profile", status_code=303)
    if "@" not in clean_email or "." not in clean_email.split("@", 1)[-1]:
        _flash(request, "Enter a valid email address.")
        return RedirectResponse("/profile", status_code=303)

    taken = db.scalar(
        select(User.id).where(User.email == clean_email, User.id != user.id)
    )
    if taken is not None:
        _flash(request, "That email address is already in use.")
        return RedirectResponse("/profile", status_code=303)

    user.full_name = clean_name
    user.email = clean_email
    db.commit()
    _flash(request, "Profile updated successfully.")
    return RedirectResponse("/profile", status_code=303)


@router.post("/avatar")
async def upload_avatar(
    request: Request,
    avatar: UploadFile = File(None),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if avatar is None or not avatar.filename:
        _flash(request, "Choose an image file to upload.")
        return RedirectResponse("/profile", status_code=303)

    ext = _ALLOWED_EXTS.get(avatar.content_type or "")
    if ext is None:
        _flash(request, "Upload a PNG, JPG, WEBP, or GIF image.")
        return RedirectResponse("/profile", status_code=303)

    content = await avatar.read()
    if not content or len(content) > _MAX_AVATAR_BYTES:
        _flash(request, "Profile picture must be under 2 MB.")
        return RedirectResponse("/profile", status_code=303)

    _AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"user-{user.id}-{secrets.token_hex(6)}{ext}"
    (_AVATAR_DIR / filename).write_bytes(content)

    _delete_local_avatar(user.avatar_url)
    user.avatar_url = f"/static/uploads/avatars/{filename}"
    db.commit()
    _flash(request, "Profile picture updated.")
    return RedirectResponse("/profile", status_code=303)


@router.post("/avatar/remove")
async def remove_avatar(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    _delete_local_avatar(user.avatar_url)
    user.avatar_url = None
    db.commit()
    _flash(request, "Profile picture removed.")
    return RedirectResponse("/profile", status_code=303)


@router.post("/password")
async def update_password(
    request: Request,
    current_password: str = Form(""),
    new_password: str = Form(""),
    password_confirm: str = Form(""),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)

    if not verify_password(current_password, user.hashed_password):
        _flash(request, "Current password is incorrect.")
        return RedirectResponse("/profile", status_code=303)
    if len(new_password) < 8:
        _flash(request, "New password must be at least 8 characters.")
        return RedirectResponse("/profile", status_code=303)
    if new_password != password_confirm:
        _flash(request, "New passwords do not match.")
        return RedirectResponse("/profile", status_code=303)

    user.hashed_password = hash_password(new_password)
    db.commit()
    _flash(request, "Password updated successfully.")
    return RedirectResponse("/profile", status_code=303)


@router.post("/store")
async def update_store(
    request: Request,
    business_name: str = Form(""),
    currency: str = Form("NGN"),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    if membership_service.role_in_business(db, user.id, business.id) != "owner":
        _flash(request, "Only owners can update store settings.")
        return RedirectResponse("/profile", status_code=303)

    clean_name = business_name.strip()
    if len(clean_name) < 2 or len(clean_name) > 255:
        _flash(request, "Store name must be 2–255 characters.")
        return RedirectResponse("/profile", status_code=303)
    clean_currency = currency.strip().upper()
    if clean_currency not in _ALLOWED_CURRENCIES:
        clean_currency = "NGN"

    business.name = clean_name
    business.currency = clean_currency
    db.commit()
    _flash(request, "Store settings updated.")
    return RedirectResponse("/profile", status_code=303)


@router.post("/preferences")
async def update_preferences(
    request: Request,
    default_days: str = Form("30"),
    user=Depends(get_current_user),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    try:
        days = int(default_days)
        if days not in (7, 30, 90, 365):
            days = 30
    except ValueError:
        days = 30
    request.session["default_days"] = days
    _flash(request, "Preferences saved.")
    return RedirectResponse("/profile", status_code=303)


@router.post("/switch")
async def switch_workspace(
    request: Request,
    business_id: str = Form(""),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    try:
        target_id = int(business_id)
    except ValueError:
        return RedirectResponse("/profile", status_code=303)

    if membership_service.role_in_business(db, user.id, target_id) is None:
        _flash(request, "You do not belong to that workspace.")
        return RedirectResponse("/profile", status_code=303)

    request.session["business_id"] = target_id
    _flash(request, "Switched active workspace.")
    return RedirectResponse("/profile", status_code=303)


@router.post("/leave")
async def leave_workspace(
    request: Request,
    membership_id: str = Form(""),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    try:
        mid = int(membership_id)
    except ValueError:
        return RedirectResponse("/profile", status_code=303)

    membership = db.scalar(
        select(Membership).where(Membership.id == mid, Membership.user_id == user.id)
    )
    if membership is None:
        _flash(request, "Membership not found.")
        return RedirectResponse("/profile", status_code=303)

    try:
        membership_service.remove_member(db, membership.business_id, membership.id)
    except MembershipError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/profile", status_code=303)

    if request.session.get("business_id") == membership.business_id:
        request.session.pop("business_id", None)
    _flash(request, "Left workspace.")
    return RedirectResponse("/profile", status_code=303)
