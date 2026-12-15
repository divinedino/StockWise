"""Membership business logic: who belongs to which business, with which role."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.membership import Membership
from ..models.user import User


class MembershipError(ValueError):
    """Expected membership failure (unknown account, duplicate, last owner)."""


def list_members(db: Session, business_id: int) -> list[tuple[Membership, User]]:
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.business_id == business_id)
        .order_by(Membership.role.asc(), User.full_name.asc())
    ).all()
    return [(membership, user) for membership, user in rows]


def role_in_business(db: Session, user_id: int, business_id: int) -> str | None:
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id, Membership.business_id == business_id
        )
    )
    return membership.role if membership else None


def add_member(db: Session, business_id: int, email: str, role: str = "staff") -> Membership:
    """Attach an existing account to this business in the given role."""
    if role not in {"staff", "owner"}:
        raise MembershipError("Role must be staff or owner.")
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise MembershipError("No account with that email exists yet. Ask them to sign up first.")
    if role_in_business(db, user.id, business_id) is not None:
        raise MembershipError("That person is already a member of this business.")
    membership = Membership(user_id=user.id, business_id=business_id, role=role)
    db.add(membership)
    db.commit()
    return membership


def remove_member(db: Session, business_id: int, membership_id: int) -> None:
    membership = db.scalar(
        select(Membership).where(
            Membership.id == membership_id, Membership.business_id == business_id
        )
    )
    if membership is None:
        raise MembershipError("Membership not found.")
    owners = (
        db.scalars(
            select(Membership).where(
                Membership.business_id == business_id, Membership.role == "owner"
            )
        ).all()
        or []
    )
    if membership.role == "owner" and len(owners) <= 1:
        raise MembershipError("A business needs at least one owner.")
    db.delete(membership)
    db.commit()
