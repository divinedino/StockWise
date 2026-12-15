"""Unit tests for auth_service transaction behaviour."""

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import Business, Membership, User
from app.schemas.auth import RegisterData
from app.security import hash_password, verify_password
from app.services.auth_service import AuthError, authenticate, register_user


def setup_function():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def test_hashing_roundtrip():
    hashed = hash_password("s3cret-password")
    assert hashed != "s3cret-password"
    assert verify_password("s3cret-password", hashed)
    assert not verify_password("wrong-password", hashed)


def test_register_leaves_no_partial_rows_on_duplicate():
    data = RegisterData(
        full_name="Ada Okafor",
        email="ada@example.com",
        business_name="Ada Stores",
        password="correct-horse-1",
    )
    db = SessionLocal()
    try:
        register_user(db, data)
        db.close()

        db = SessionLocal()
        try:
            register_user(db, data)
        except AuthError:
            pass
        else:
            raise AssertionError("duplicate email must raise AuthError")

        users = db.scalars(select(User)).all()
        businesses = db.scalars(select(Business)).all()
        memberships = db.scalars(select(Membership)).all()
        assert len(users) == 1
        assert len(businesses) == 1
        assert len(memberships) == 1
    finally:
        db.close()
