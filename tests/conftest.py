"""Test configuration.

A throwaway SQLite database and temp upload dir are used so the real
MySQL database in .env is never touched. Env vars are set (to empty
where a key must be absent) BEFORE any backend import, because the
backend modules call load_dotenv() at import time and dotenv does not
override variables that are already present.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="mychatgpt-tests-"))

os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["SECRET_KEY"] = "test-secret-key-for-mychatgpt-tests-only-0123456789"
os.environ["MCP_ENABLED"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"
for _key in (
    "CLOUDFLARE_ACCOUNT_ID",
    "CLOUDFLARE_API_TOKEN",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
    "AI_PROVIDER",
):
    os.environ[_key] = ""

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def _db_tables():
    from backend.app.database.connection import Base, engine
    from backend.app.database import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture()
def client(_db_tables):
    from fastapi.testclient import TestClient

    from backend.app.main import app

    with TestClient(app) as test_client:
        yield test_client


_counter = {"n": 0}


def unique_email(prefix="user"):
    _counter["n"] += 1
    return f"{prefix}{_counter['n']}@example.com"


def register_and_login(client, prefix="user", password="password123"):
    email = unique_email(prefix)
    resp = client.post(
        "/api/register",
        json={"name": "Test User", "email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text

    resp = client.post(
        "/api/login", json={"email": email, "password": password}
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return data["access_token"], data["user"], email, password


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}
