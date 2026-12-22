"""Authentication business logic. Routes stay thin; rules live here."""

import time

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models.business import Business
from ..models.membership import Membership
from ..models.user import User
from ..schemas.auth import RegisterData
from ..security import hash_password, verify_password


class AuthError(ValueError):
    """Raised for any expected authentication failure (bad input, duplicate email)."""


# --- Login throttling (single-process, in-memory; enough for this deployment) ---
MAX_LOGIN_FAILURES = 5
LOCK_SECONDS = 15 * 60

_login_failures: dict[str, int] = {}
_login_locked_until: dict[str, float] = {}
_now = time.monotonic  # swappable seam for deterministic tests


def register_login_failure(email: str) -> None:
    key = email.strip().lower()
    _login_failures[key] = _login_failures.get(key, 0) + 1
    if _login_failures[key] >= MAX_LOGIN_FAILURES:
        _login_locked_until[key] = _now() + LOCK_SECONDS


def login_is_locked(email: str) -> bool:
    key = email.strip().lower()
    until = _login_locked_until.get(key)
    return until is not None and until > _now()


def reset_login_failures(email: str) -> None:
    key = email.strip().lower()
    _login_failures.pop(key, None)
    _login_locked_until.pop(key, None)


def register_user(db: Session, data: RegisterData) -> User:
    """Create user, business and owner membership in one transaction.

    Either all three rows commit, or none do: a business without its owner, or
    an owner without a business, must never exist.
    """
    existing = db.scalar(select(User).where(User.email == data.email))
    if existing is not None:
        raise AuthError("An account with this email already exists.")

    user = User(
        email=data.email,
        full_name=data.full_name,
        hashed_password=hash_password(data.password),
    )
    business = Business(name=data.business_name)
    db.add(user)
    db.add(business)
    db.flush()  # assign ids so the membership foreign keys are valid

    db.add(Membership(user_id=user.id, business_id=business.id, role="owner"))
    try:
        db.commit()
    except IntegrityError as exc:  # concurrent registration with the same email
        db.rollback()
        raise AuthError("An account with this email already exists.") from exc
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    normalized = email.strip().lower()
    if login_is_locked(normalized):
        raise AuthError("Too many failed sign-in attempts. Try again in about 15 minutes.")
    user = db.scalar(select(User).where(User.email == normalized))
    if user is None or not verify_password(password, user.hashed_password):
        # Identical message for unknown email and wrong password: no account
        # enumeration through the login form.
        raise AuthError("Incorrect email or password.")
    if not user.is_active:
        raise AuthError("This account is disabled.")
    return user
