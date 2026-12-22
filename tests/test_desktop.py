"""Desktop launcher tests: environment/port/key helpers, plus a headless boot.

The helpers are tested directly; `test_headless_process_serves_app` runs
desktop.py as a real subprocess in headless mode against a throwaway data
directory, then talks HTTP to the port it announces.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_configure_environment_respects_existing_values(monkeypatch, tmp_path):
    monkeypatch.setenv("STOCKWISE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STOCKWISE_DATABASE_URL", "sqlite:///./keep-me.db")
    monkeypatch.setenv("STOCKWISE_SECRET_KEY", "keep-me-key")

    import desktop

    desktop.configure_environment()

    assert os.environ["STOCKWISE_DATABASE_URL"] == "sqlite:///./keep-me.db"
    assert os.environ["STOCKWISE_SECRET_KEY"] == "keep-me-key"


def test_configure_environment_seeds_url_and_persistent_key(monkeypatch, tmp_path):
    monkeypatch.setenv("STOCKWISE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("STOCKWISE_DATABASE_URL", raising=False)
    monkeypatch.delenv("STOCKWISE_SECRET_KEY", raising=False)

    import desktop

    desktop.configure_environment()
    first_key = os.environ["STOCKWISE_SECRET_KEY"]
    assert os.environ["STOCKWISE_DATABASE_URL"].startswith("sqlite:///")
    assert "keep-me" not in os.environ["STOCKWISE_DATABASE_URL"]
    assert (tmp_path / "stockwise.db").as_posix() in os.environ["STOCKWISE_DATABASE_URL"]
    assert len(first_key) == 64  # secrets.token_hex(32)

    # A second configuration reuses the same key file instead of rotating it.
    monkeypatch.delenv("STOCKWISE_SECRET_KEY", raising=False)
    desktop.configure_environment()
    assert os.environ["STOCKWISE_SECRET_KEY"] == first_key


def test_find_free_port_yields_distinct_usable_ports():
    import desktop

    ports = {desktop.find_free_port() for _ in range(5)}
    assert len(ports) == 5
    for port in ports:
        assert 1024 <= port <= 65535


def test_database_url_uses_forward_slashes(tmp_path):
    import desktop

    url = desktop.database_url_for(tmp_path)
    assert "\\" not in url
    assert url.startswith("sqlite:///")


def test_headless_process_serves_app(tmp_path):
    data_dir = tmp_path / "data"
    url_file = tmp_path / "url.txt"
    env = os.environ.copy()
    env.update(
        {
            "STOCKWISE_DATA_DIR": str(data_dir),
            "STOCKWISE_DESKTOP_HEADLESS": "1",
            "STOCKWISE_DESKTOP_URL_FILE": str(url_file),
        }
    )
    env.pop("STOCKWISE_DATABASE_URL", None)
    env.pop("STOCKWISE_SECRET_KEY", None)

    process = subprocess.Popen(
        [sys.executable, str(PROJECT_ROOT / "desktop.py")],
        cwd=PROJECT_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        url = None
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and url is None:
            if url_file.exists():
                url = url_file.read_text(encoding="utf-8").strip()
            elif process.poll() is not None:  # exited early: fail loudly
                output = process.stdout.read() if process.stdout else ""
                raise AssertionError(f"desktop.py exited early:\n{output}")
            else:
                time.sleep(0.2)

        assert url, "desktop.py never announced its URL"

        import re
        token_re = re.compile(r'name="csrf_token" value="([0-9a-f]+)"')

        client = httpx.Client(base_url=url, follow_redirects=False, timeout=10)
        assert client.get("/").status_code == 200
        reg_page = client.get("/register")
        reg_token = token_re.search(reg_page.text).group(1)
        response = client.post(
            "/register",
            data={
                "csrf_token": reg_token,
                "full_name": "Ada Okafor", "email": "ada@example.com",
                "business_name": "Ada Stores", "password": "correct-horse-1",
                "password_confirm": "correct-horse-1",
            },
        )
        assert response.status_code == 303 and response.headers["location"] == "/login"
        login_page = client.get("/login")
        login_token = token_re.search(login_page.text).group(1)
        login = client.post(
            "/login",
            data={"csrf_token": login_token, "email": "ada@example.com", "password": "correct-horse-1"},
        )
        assert login.status_code == 303 and login.headers["location"] == "/dashboard"
        assert client.get("/dashboard").status_code == 200

        # The desktop run migrated its own database and persisted the session key.
        assert (data_dir / "stockwise.db").exists()
        assert len((data_dir / "session.key").read_text(encoding="utf-8").strip()) == 64
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
