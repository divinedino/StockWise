"""Shared FastAPI dependencies."""

from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .database import get_db
from .models.business import Business
from .models.membership import Membership
from .models.user import User
from .services.membership_service import count_notifications


def get_current_user(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    """Resolve the signed-in user from the browser session, or None."""
    user_id = request.session.get("user_id")
    if user_id is None:
        request.state.notification_count = 0
        return None
    user = db.get(User, user_id)
    request.state.notification_count = (
        count_notifications(db, user.id) if user is not None else 0
    )
    return user


async def require_csrf(request: Request) -> None:
    """Reject state-changing requests whose form lacks the session CSRF token."""
    if request.method == "GET":
        return
    form = await request.form()
    token = form.get("csrf_token")
    if not token or token != request.session.get("csrf_token"):
        raise HTTPException(status_code=400, detail="Invalid CSRF token.")


def resolve_active_business(
    db: Session, user: User, session_business_id: int | None = None
) -> Business:
    """The business the user currently works in.

    Preference order: the business chosen at login when the user still holds a
    membership for it, then an owner membership, then any membership. This is
    what lets staff land inside the business they were added to rather than the
    business their own signup created.

    A plain function, not a dependency, so page routes can check authentication
    and redirect to /login before any tenant lookup happens.
    """
    memberships = db.query(Membership).filter(Membership.user_id == user.id).all()
    if not memberships:
        raise HTTPException(status_code=403, detail="No business linked to this account")

    chosen = next(
        (m for m in memberships if session_business_id is not None and m.business_id == session_business_id),
        None,
    )
    if chosen is None:
        memberships.sort(key=lambda m: (m.role != "owner", m.id))
        chosen = memberships[0]
    return db.get(Business, chosen.business_id)
