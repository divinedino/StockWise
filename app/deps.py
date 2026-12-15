"""Shared FastAPI dependencies."""

from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .database import get_db
from .models.business import Business
from .models.membership import Membership
from .models.user import User


def get_current_user(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    """Resolve the signed-in user from the browser session, or None."""
    user_id = request.session.get("user_id")
    if user_id is None:
        return None
    return db.get(User, user_id)


def resolve_active_business(db: Session, user: User) -> Business:
    """Resolve the business the user currently works in.

    A plain function, not a dependency, so page routes can check authentication
    and redirect to /login before any tenant lookup happens.

    Phase 1 keeps a single owner business per registration. A later phase will
    turn this into an explicit selection backed by the membership table, which
    is why it already resolves through memberships rather than a direct link.
    """
    membership = (
        db.query(Membership)
        .filter(Membership.user_id == user.id, Membership.role == "owner")
        .first()
    )
    if membership is None:
        raise HTTPException(status_code=403, detail="No business linked to this account")
    return db.get(Business, membership.business_id)
