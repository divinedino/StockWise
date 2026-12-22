"""Membership business logic: who belongs to which business, with which role."""

from datetime import datetime, timezone

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from ..models.business import Business
from ..models.business_invitation import BusinessInvitation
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


def create_invitation(
    db: Session,
    business_id: int,
    inviter_user_id: int,
    email: str,
    role: str = "staff",
) -> BusinessInvitation:
    """Invite an existing account to join a business."""
    if role not in {"staff", "owner"}:
        raise MembershipError("Role must be staff or owner.")
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise MembershipError("No StockWise account with that email exists. Ask them to sign up first.")
    if role_in_business(db, user.id, business_id) is not None:
        raise MembershipError("That person is already a member of this business.")
    pending = db.scalar(
        select(BusinessInvitation).where(
            BusinessInvitation.business_id == business_id,
            BusinessInvitation.invitee_user_id == user.id,
            BusinessInvitation.status == "pending",
        )
    )
    if pending is not None:
        raise MembershipError("An invitation is already pending for that person.")
    invitation = BusinessInvitation(
        business_id=business_id,
        inviter_user_id=inviter_user_id,
        invitee_user_id=user.id,
        role=role,
    )
    db.add(invitation)
    db.commit()
    return invitation


def list_received_invitations(
    db: Session, user_id: int
) -> list[tuple[BusinessInvitation, Business, User]]:
    return db.execute(
        select(BusinessInvitation, Business, User)
        .join(Business, Business.id == BusinessInvitation.business_id)
        .join(User, User.id == BusinessInvitation.inviter_user_id)
        .where(
            BusinessInvitation.invitee_user_id == user_id,
        )
        .order_by(BusinessInvitation.created_at.desc(), BusinessInvitation.id.desc())
    ).all()


def list_sent_invitations(
    db: Session, business_id: int
) -> list[tuple[BusinessInvitation, User]]:
    return db.execute(
        select(BusinessInvitation, User)
        .join(User, User.id == BusinessInvitation.invitee_user_id)
        .where(BusinessInvitation.business_id == business_id)
        .order_by(BusinessInvitation.created_at.desc(), BusinessInvitation.id.desc())
    ).all()


def list_invitation_responses(
    db: Session, user_id: int
) -> list[tuple[BusinessInvitation, Business, User]]:
    return db.execute(
        select(BusinessInvitation, Business, User)
        .join(Business, Business.id == BusinessInvitation.business_id)
        .join(User, User.id == BusinessInvitation.invitee_user_id)
        .where(
            BusinessInvitation.inviter_user_id == user_id,
            BusinessInvitation.status.in_(("accepted", "declined")),
        )
        .order_by(BusinessInvitation.responded_at.desc(), BusinessInvitation.id.desc())
    ).all()


def mark_responses_read(db: Session, user_id: int, invitation_ids: list[int]) -> None:
    if not invitation_ids:
        return
    db.execute(
        update(BusinessInvitation)
        .where(
            BusinessInvitation.id.in_(invitation_ids),
            BusinessInvitation.inviter_user_id == user_id,
            BusinessInvitation.status.in_(("accepted", "declined")),
            BusinessInvitation.inviter_read_at.is_(None),
        )
        .values(inviter_read_at=datetime.now(timezone.utc))
    )
    db.commit()


def count_notifications(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(BusinessInvitation)
            .where(
                or_(
                    and_(
                        BusinessInvitation.invitee_user_id == user_id,
                        BusinessInvitation.status == "pending",
                    ),
                    and_(
                        BusinessInvitation.inviter_user_id == user_id,
                        BusinessInvitation.status.in_(("accepted", "declined")),
                        BusinessInvitation.inviter_read_at.is_(None),
                    ),
                )
            )
        )
        or 0
    )


def respond_to_invitation(
    db: Session, user_id: int, invitation_id: int, *, accept: bool
) -> BusinessInvitation:
    invitation = db.scalar(
        select(BusinessInvitation).where(
            BusinessInvitation.id == invitation_id,
            BusinessInvitation.invitee_user_id == user_id,
            BusinessInvitation.status == "pending",
        )
    )
    if invitation is None:
        raise MembershipError("Invitation not found or already handled.")

    if accept:
        if role_in_business(db, user_id, invitation.business_id) is None:
            db.add(
                Membership(
                    user_id=user_id,
                    business_id=invitation.business_id,
                    role=invitation.role,
                )
            )
        invitation.status = "accepted"
    else:
        invitation.status = "declined"
    invitation.inviter_read_at = None
    invitation.responded_at = datetime.now(timezone.utc)
    db.commit()
    return invitation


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
