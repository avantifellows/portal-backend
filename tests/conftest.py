import os
import sys

os.environ.update(
    JWT_SECRET_KEY="test-secret-that-is-long-enough-for-hs256",
    DB_SERVICE_URL="http://db.invalid",
    DB_SERVICE_TOKEN="test-token",
    AWS_SQS_URL="http://sqs.invalid/queue",
    AWS_DEFAULT_REGION="ap-south-1",
    LOGIN_ATTEMPTS_TABLE="",
)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import db_http  # noqa: E402
from main import app  # noqa: E402
from services import auth_group_service, school_service, session_service  # noqa: E402
from services.token_service import issue_session_tokens  # noqa: E402


class Response:
    def __init__(self, body, status_code=200):
        self.body, self.status_code, self.text = body, status_code, str(body)

    def json(self):
        return self.body


class FakeDb:
    """db-service stand-in: answers by URL suffix and records every GET."""

    def __init__(self):
        self.answers, self.calls = {}, []

    def get(self, url, params=None, **_):
        path = url.replace("http://db.invalid", "").rstrip("/")
        self.calls.append((path, dict(params or {})))
        answer = self.answers.get(path, [])
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            answer = answer(params or {})
        return answer if isinstance(answer, Response) else Response(answer)

    def count(self, path):
        return sum(1 for p, _ in self.calls if p == path)


@pytest.fixture
def db(monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(db_http, "get", fake.get)
    for cache in (
        auth_group_service._groups,
        auth_group_service._session_groups,
        session_service._sessions,
        school_service._school_lists,
    ):
        cache.clear()
    return fake


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def bearer():
    def make(kind="access_token", mode="persistent", **claims):
        data = {"user_id": "42", "group": "EnableStudents", "user_validated": True}
        tokens = issue_session_tokens("42", {**data, **claims}, session_mode=mode)
        return {"Authorization": f"Bearer {tokens[kind]}"}

    return make
