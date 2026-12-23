"""Migration CLI wrapper: `python -m app.migrate upgrade|revision -m "..."`.

Wraps alembic so day-to-day work needs no path juggling for venv Scripts,
and always targets the same database URL the application uses.
"""

import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _config() -> Config:
    cfg = Config(str(_PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(_PROJECT_ROOT / "migrations"))

    versions_dir = _PROJECT_ROOT / "migrations" / "versions"
    versions_dir.mkdir(parents=True, exist_ok=True)
    cfg.set_main_option("version_locations", str(versions_dir))

    from .config import _normalize_database_url

    url = _normalize_database_url(
        os.getenv("STOCKWISE_DATABASE_URL", "sqlite:///./stockwise.db")
    )
    # configparser interprets % as interpolation; escape it for storage.
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in {"upgrade", "revision"}:
        print("usage: python -m app.migrate upgrade | revision -m 'message'")
        return 2

    if argv[0] == "upgrade":
        command.upgrade(_config(), "head")
        print("database is at head")
        return 0

    message = _message_from(argv[1:])
    command.revision(_config(), message=message, autogenerate=True)
    print("revision drafted; review migrations/versions before upgrading")
    return 0


def _message_from(args: list[str]) -> str:
    if "-m" in args:
        index = args.index("-m")
        if index + 1 < len(args):
            return args[index + 1]
    return "schema change"


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
