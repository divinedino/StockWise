"""Invitation inbox and recipient responses."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_csrf, resolve_active_business
from ..services import membership_service
from ..services.membership_service import MembershipError
from ..templating import render

router = APIRouter(prefix="/invitations", dependencies=[Depends(require_csrf)])


def _flash(request: Request, message: str) -> None:
    request.session["flash"] = message


@router.get("")
async def invitation_inbox(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    business = resolve_active_business(db, user, request.session.get("business_id"))
    received_invitations = membership_service.list_received_invitations(db, user.id)
    response_notifications = membership_service.list_invitation_responses(db, user.id)
    membership_service.mark_responses_read(
        db,
        user.id,
        [
            invitation.id
            for invitation, _, _ in response_notifications
            if invitation.inviter_read_at is None
        ],
    )
    request.state.notification_count = membership_service.count_notifications(db, user.id)
    return render(
        request,
        "invitations/index.html",
        user=user,
        business=business,
        received_invitations=received_invitations,
        response_notifications=response_notifications,
    )


@router.post("/{invitation_id}/accept")
async def accept_invitation(
    request: Request,
    invitation_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    try:
        membership_service.respond_to_invitation(
            db, user.id, invitation_id, accept=True
        )
    except MembershipError as exc:
        _flash(request, str(exc))
    else:
        _flash(request, "Invitation accepted. You can switch workspaces from your profile.")
    return RedirectResponse("/invitations", status_code=303)


@router.post("/{invitation_id}/decline")
async def decline_invitation(
    request: Request,
    invitation_id: int,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    try:
        membership_service.respond_to_invitation(
            db, user.id, invitation_id, accept=False
        )
    except MembershipError as exc:
        _flash(request, str(exc))
    else:
        _flash(request, "Invitation declined.")
    return RedirectResponse("/invitations", status_code=303)
