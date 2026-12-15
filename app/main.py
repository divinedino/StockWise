"""Application factory."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .config import settings
from .database import Base, engine
from .models import (  # noqa: F401 (metadata registration)
    Business,
    Category,
    Membership,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    User,
)
from .routes import auth, categories, forecast, movements, pages, products, reports, sales

_STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name)

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie=settings.session_cookie_name,
    )

    # Dev convenience only; Alembic migrations replace this in a later phase.
    Base.metadata.create_all(bind=engine)

    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    app.include_router(auth.router)
    app.include_router(categories.router)
    app.include_router(products.router)
    app.include_router(sales.router)
    app.include_router(movements.router)
    app.include_router(reports.router)
    app.include_router(forecast.router)
    app.include_router(pages.router)
    return app


app = create_app()
