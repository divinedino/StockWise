"""Team membership routes. The list is visible to every member; adding and
removing members is reserved for owners, enforced here rather than in the UI."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_csrf, resolve_active_business
from ..services import membership_service
from ..services.membership_service import MembershipError
from ..templating import render

router = APIRouter(prefix="/members", dependencies=[Depends(require_csrf)])


def _flash(request: Request, message: str) -> None:
    request.session["flash"] = message


def _is_owner(db: Session, user, business_id: int) -> bool:
    return membership_service.role_in_business(db, user.id, business_id) == "owner"


@router.get("")
async def members_page(
    request: Request,
    q: str = "",
    role: str = "",
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))

    all_members = membership_service.list_members(db, business.id)
    total_members = len(all_members)
    owner_count = sum(1 for m, _ in all_members if m.role == "owner")
    staff_count = sum(1 for m, _ in all_members if m.role == "staff")

    valid_role = role if role in ("owner", "staff") else ""
    q_lower = q.strip().lower()
    filtered_members = [
        (m, u)
        for m, u in all_members
        if (not valid_role or m.role == valid_role)
        and (not q_lower or q_lower in u.full_name.lower() or q_lower in u.email.lower())
    ]
    is_owner = _is_owner(db, user, business.id)
    sent_invitations = (
        membership_service.list_sent_invitations(db, business.id) if is_owner else []
    )

    return render(
        request,
        "members/list.html",
        user=user,
        business=business,
        members=filtered_members,
        total_members=total_members,
        owner_count=owner_count,
        staff_count=staff_count,
        q=q,
        role_filter=valid_role,
        is_owner=is_owner,
        sent_invitations=sent_invitations,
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

    if request.session.get("demo_mode"):
        _flash(request, "Team invitations are disabled in the demo workspace.")
        return RedirectResponse("/members", status_code=303)

    if not _is_owner(db, user, business.id):
        _flash(request, "Only owners can manage team members.")
        return RedirectResponse("/members", status_code=303)

    try:
        membership_service.create_invitation(db, business.id, user.id, email, role)
    except MembershipError as exc:
        _flash(request, str(exc))
        return RedirectResponse("/members", status_code=303)

    _flash(
        request,
        f"Invitation sent to {email.strip().lower()}. "
        "The recipient can respond in their Invitations inbox.",
    )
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
