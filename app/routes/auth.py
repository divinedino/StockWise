"""Authentication routes: register, login, logout."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_csrf
from ..models.membership import Membership
from ..schemas.auth import LoginData, RegisterData
from ..services.auth_service import (
    AuthError,
    authenticate,
    register_login_failure,
    register_user,
    reset_login_failures,
)
from ..templating import render

router = APIRouter(dependencies=[Depends(require_csrf)])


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
        request.session.pop("flash", None)
        return render(request, "auth/register.html", form=form, form_error=message)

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
        reset_login_failures(data.email)
    except AuthError as exc:
        register_login_failure(email)
        request.session.pop("flash", None)
        return render(
            request,
            "auth/login.html",
            form={"email": email},
            form_error=str(exc),
        )
    except ValueError as exc:
        register_login_failure(email)
        request.session.pop("flash", None)
        return render(
            request,
            "auth/login.html",
            form={"email": email},
            form_error=_pydantic_message(exc),
        )

    request.session.pop("demo_mode", None)
    request.session["user_id"] = user.id

    memberships = (
        db.query(Membership).filter(Membership.user_id == user.id).all()
    )
    if not memberships:
        request.session.clear()
        return render(
            request,
            "auth/login.html",
            form={"email": email},
            form_error="This account has no business access yet.",
        )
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
    return RedirectResponse("/", status_code=303)
