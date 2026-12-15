"""Jinja2 environment and a render helper that injects shared context."""

from pathlib import Path
from typing import Any

from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from .config import settings
from .models.user import User

_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"

templates = Jinja2Templates(directory=str(_TEMPLATE_DIR))


def render(request: Request, name: str, user: User | None = None, **context: Any):
    """Render a template with app settings, current user and flash message."""
    flash = request.session.pop("flash", None)
    return templates.TemplateResponse(
        request,
        name,
        {
            "app_name": settings.app_name,
            "current_user": user,
            "flash": flash,
            **context,
        },
    )
