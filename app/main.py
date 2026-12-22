"""Application factory."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .config import settings
from .routes import (  # noqa: F401 (routers, wired below)
    auth,
    categories,
    forecast,
    invitations,
    members,
    movements,
    pages,
    products,
    profile,
    reports,
    sales,
)

_STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name)

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie=settings.session_cookie_name,
    )

    # Schema management moved to Alembic: run `python -m app.migrate upgrade`
    # (see README) instead of relying on table auto-creation.

    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    app.include_router(auth.router)
    app.include_router(categories.router)
    app.include_router(products.router)
    app.include_router(sales.router)
    app.include_router(movements.router)
    app.include_router(reports.router)
    app.include_router(forecast.router)
    app.include_router(invitations.router)
    app.include_router(members.router)
    app.include_router(profile.router)
    app.include_router(pages.router)
    return app


app = create_app()
