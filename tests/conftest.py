"""Test configuration: throwaway SQLite database plus a CSRF-aware client."""

import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_tmp_dir = tempfile.mkdtemp(prefix="stockwise-test-")
os.environ["STOCKWISE_DATABASE_URL"] = f"sqlite:///{_tmp_dir.replace(os.sep, '/')}/test.db"
os.environ["STOCKWISE_SECRET_KEY"] = "test-secret"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

_TOKEN_RE = re.compile(rb'name="csrf_token" value="([0-9a-f]+)"')


class CsrfClient:
    """TestClient wrapper that captures the session CSRF token from rendered
    pages and injects it into every POST, mirroring a real browser form."""

    def __init__(self, inner: TestClient) -> None:
        self._inner = inner
        self._token = None

    def _remember(self, response) -> None:
        match = _TOKEN_RE.search(response.content)
        if match:
            self._token = match.group(1).decode()

    def _ensure_token(self) -> None:
        if self._token is None:
            self._remember(self._inner.get("/login"))

    def get(self, *args, **kwargs):
        response = self._inner.get(*args, **kwargs)
        self._remember(response)
        return response

    def post(self, *args, **kwargs):
        self._ensure_token()
        data = kwargs.get("data")
        files = kwargs.get("files")
        if self._token is not None:
            if data is None:
                kwargs["data"] = {"csrf_token": self._token}
            elif isinstance(data, dict) and "csrf_token" not in data:
                injected = dict(data)
                injected["csrf_token"] = self._token
                kwargs["data"] = injected
        response = self._inner.post(*args, **kwargs)
        self._remember(response)
        return response


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield CsrfClient(test_client)
