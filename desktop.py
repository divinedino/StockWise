"""StockWise desktop launcher.

Runs the exact same FastAPI app in a background uvicorn server on a free
localhost port, then shows it in a native window via PyWebView. The web flow
and the desktop flow therefore share one codebase, one database layer, and one
migration path.

Environment knobs (all optional):
- STOCKWISE_DATABASE_URL / STOCKWISE_SECRET_KEY: honoured as-is when set.
- STOCKWISE_DATA_DIR: where the desktop build keeps its SQLite database and
  session key (defaults to %LOCALAPPDATA%/StockWise).
- STOCKWISE_DESKTOP_HEADLESS=1: start the server but skip the native window,
  for automated verification only.
- STOCKWISE_DESKTOP_URL_FILE: write the served URL to this file when set,
  so tests and smoke scripts can discover the port.
"""

import os
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
APP_NAME = "StockWise"
_KEY_FILE = "session.key"
_DATABASE_FILE = "stockwise.db"

_HEADLESS_FLAG = "STOCKWISE_DESKTOP_HEADLESS"
_URL_FILE_FLAG = "STOCKWISE_DESKTOP_URL_FILE"


def app_data_dir() -> Path:
    """A stable per-user directory, overridable for tests."""
    base = os.getenv("STOCKWISE_DATA_DIR")
    if base:
        directory = Path(base)
    else:
        local_app_data = os.getenv("LOCALAPPDATA") or str(Path.home())
        directory = Path(local_app_data) / APP_NAME
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def database_url_for(data_dir: Path) -> str:
    """A SQLite URL with forward slashes so SQLAlchemy parses it on Windows."""
    return f"sqlite:///{(data_dir / _DATABASE_FILE).as_posix()}"


def load_or_create_secret_key(data_dir: Path) -> str:
    """A persistent session key so logins survive desktop restarts."""
    key_file = data_dir / _KEY_FILE
    if key_file.exists():
        key = key_file.read_text(encoding="utf-8").strip()
        if key:
            return key
    key = secrets.token_hex(32)
    key_file.write_text(key, encoding="utf-8")
    return key


def find_free_port() -> int:
    """Ask the OS for a free localhost port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def configure_environment() -> None:
    """Set the database URL and session key before any `app` import."""
    data_dir = app_data_dir()
    if not os.getenv("STOCKWISE_DATABASE_URL"):
        os.environ["STOCKWISE_DATABASE_URL"] = database_url_for(data_dir)
    if not os.getenv("STOCKWISE_SECRET_KEY"):
        os.environ["STOCKWISE_SECRET_KEY"] = load_or_create_secret_key(data_dir)


def run_migrations() -> None:
    from app.migrate import main

    if main(["upgrade"]) != 0:
        raise RuntimeError("database migrations failed")


def start_server(port: int):
    """Run uvicorn in a daemon thread; returns the server for shutdown."""
    import uvicorn

    config = uvicorn.Config(
        "app.main:app", host="127.0.0.1", port=port, log_level="warning"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="stockwise-server")
    thread.start()

    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if server.started:
            return server
        if thread.is_alive() is False:
            raise RuntimeError("uvicorn thread exited before starting")
        time.sleep(0.05)
    raise RuntimeError("uvicorn did not start within 30 seconds")


def open_native_window(url: str) -> None:
    import webview

    webview.create_window(APP_NAME, url, width=1280, height=820, min_size=(960, 640))
    webview.start()


def _announce_url(url: str) -> None:
    print(f"{APP_NAME} running at {url}", flush=True)
    target = os.getenv(_URL_FILE_FLAG)
    if target:
        Path(target).write_text(url, encoding="utf-8")


def main() -> int:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    configure_environment()
    run_migrations()

    port = find_free_port()
    url = f"http://127.0.0.1:{port}"
    server = start_server(port)
    _announce_url(url)

    try:
        if os.getenv(_HEADLESS_FLAG) == "1":
            print("headless mode: press Ctrl+C to stop", flush=True)
            while True:
                time.sleep(0.5)
        else:
            open_native_window(url)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        time.sleep(0.2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
