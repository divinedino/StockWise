"""Team membership routes. The list is visible to every member; adding and
removing members is reserved for owners, enforced here rather than in the UI."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, resolve_active_business
from ..services import membership_service
from ..services.membership_service import MembershipError
from ..templating import render

router = APIRouter(prefix="/members")


def _flash(request: Request, message: str) -> None:
    request.session["flash"] = message


def _is_owner(db: Session, user, business_id: int) -> bool:
    return membership_service.role_in_business(db, user.id, business_id) == "owner"


@router.get("")
async def members_page(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    members = membership_service.list_members(db, business.id)
    return render(
        request,
        "members/list.html",
        user=user,
        business=business,
        members=members,
        is_owner=_is_owner(db, user, business.id),
    )


@router.post("/add")
async def add(
    request: Request,
    email: str = Form(""),
    role: str = Form("staff"),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    if not _is_owner(db, user, business.id):
        _flash(request, "Only owners can manage team members.")
        return RedirectResponse("/members", status_code=303)

    try:
        membership_service.add_member(db, business.id, email, role)
    except MembershipError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/members", status_code=303)

    _flash(request, f"Added {email.strip().lower()} as {role}.")
    return RedirectResponse("/members", status_code=303)


@router.post("/{membership_id}/remove")
async def remove(
    request: Request,
    membership_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    if not _is_owner(db, user, business.id):
        _flash(request, "Only owners can manage team members.")
        return RedirectResponse("/members", status_code=303)

    try:
        membership_service.remove_member(db, business.id, membership_id)
    except MembershipError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/members", status_code=303)

    _flash(request, "Member removed.")
    return RedirectResponse("/members", status_code=303)
