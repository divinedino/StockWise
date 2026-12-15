"""Authentication routes: register, login, logout."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.membership import Membership
from ..schemas.auth import LoginData, RegisterData
from ..services.auth_service import AuthError, authenticate, register_user
from ..templating import render

router = APIRouter()


def _flash(request: Request, message: str) -> None:
    request.session["flash"] = message


def _pydantic_message(exc: ValueError) -> str:
    return str(exc).replace("\n", " ").strip()


@router.get("/register")
async def register_page(request: Request):
    return render(request, "auth/register.html")


@router.post("/register")
async def register(
    request: Request,
    full_name: str = Form(""),
    email: str = Form(""),
    business_name: str = Form(""),
    password: str = Form(""),
    password_confirm: str = Form(""),
    db: Session = Depends(get_db),
):
    form = {"full_name": full_name, "email": email, "business_name": business_name}

    def fail(message: str):
        _flash(request, message)
        return render(request, "auth/register.html", form=form)

    if password != password_confirm:
        return fail("Passwords do not match.")
    try:
        data = RegisterData(
            full_name=full_name, email=email, business_name=business_name, password=password
        )
        register_user(db, data)
    except AuthError as exc:
        return fail(str(exc))
    except ValueError as exc:  # Pydantic validation of the form payload
        return fail(_pydantic_message(exc))

    _flash(request, "Account created. You can sign in now.")
    return RedirectResponse("/login", status_code=303)


@router.get("/login")
async def login_page(request: Request):
    return render(request, "auth/login.html")


@router.post("/login")
async def login(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    db: Session = Depends(get_db),
):
    try:
        data = LoginData(email=email, password=password)
        user = authenticate(db, data.email, data.password)
    except AuthError as exc:
        _flash(request, str(exc))
        return render(request, "auth/login.html", form={"email": email})
    except ValueError as exc:
        _flash(request, _pydantic_message(exc))
        return render(request, "auth/login.html", form={"email": email})

    request.session["user_id"] = user.id

    memberships = (
        db.query(Membership).filter(Membership.user_id == user.id).all()
    )
    if not memberships:
        request.session.clear()
        _flash(request, "This account has no business access yet.")
        return render(request, "auth/login.html", form={"email": email})
    memberships.sort(key=lambda m: m.id)
    # The newest membership wins: an account invited into a shared business
    # after its own signup opens in that business, not the signup one.
    active = memberships[-1]
    request.session["business_id"] = active.business_id
    request.session["role"] = active.role
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/logout")
async def logout(request: Request):
    request.session.clear()
    _flash(request, "You have been signed out.")
    return RedirectResponse("/login", status_code=303)
