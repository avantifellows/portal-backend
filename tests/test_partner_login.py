import json

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import services.partner_service as ps
from router.auth import verify_jwt
from settings import settings

KEY = "kv-test-key"
PARTNER = {
    "name": "KV",
    "auth_group": "KVStudents",
    "batch_id": "KVStudents_2026_G10",
    "key_sha256": ps.hash_api_key(KEY),
}


@pytest.fixture(autouse=True)
def configure(monkeypatch):
    monkeypatch.setattr(settings, "PARTNER_KEYS", json.dumps([PARTNER]))
    monkeypatch.setattr(
        settings, "PORTAL_FRONTEND_URL", "https://staging-auth.example.org/"
    )


@pytest.fixture
def db(monkeypatch):
    """A tiny in-memory stand-in for db-service students, scoped by auth group."""
    students = {}
    calls = {"created": [], "batched": []}

    def get_students(student_id=None, auth_group=None, **_):
        rec = students.get((auth_group, student_id))
        return [rec] if rec else []

    def create_student(data):
        sid = data["form_data"]["student_id"]
        uid = 1000 + len(students)
        students[(data["auth_group"], sid)] = {
            "student_id": sid,
            "user": {"id": uid, "first_name": data["form_data"].get("first_name")},
        }
        calls["created"].append(data)
        return {"student_id": sid, "user_id": uid, "already_exists": False}

    def create_batch_user_record(record, batch_id):
        calls["batched"].append((record["user"]["id"], batch_id))

    monkeypatch.setattr(ps, "get_students", get_students)
    monkeypatch.setattr(ps, "create_student", create_student)
    monkeypatch.setattr(ps, "create_batch_user_record", create_batch_user_record)
    return students, calls


@pytest.fixture
def client():
    from main import app

    return TestClient(app)


def code_from(url):
    return url.split("code=", 1)[1]


def test_rejects_missing_and_wrong_key(client, db):
    r = client.post("/partner/login", json={"student_id": "KV1"})
    assert r.status_code == 401
    r = client.post(
        "/partner/login", json={"student_id": "KV1"}, headers={"X-API-Key": "nope"}
    )
    assert r.status_code == 401
    assert db[1]["created"] == []


def test_body_cannot_choose_the_group(client, db):
    r = client.post(
        "/partner/login",
        json={"student_id": "KV1", "auth_group": "EnableStudents"},
        headers={"X-API-Key": KEY},
    )
    assert r.status_code == 422


def test_first_login_creates_student_in_partner_group_and_batch(client, db):
    students, calls = db
    r = client.post(
        "/partner/login",
        json={"student_id": " KV1 ", "first_name": "Asha", "grade": 10},
        headers={"X-API-Key": KEY},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["redirect_url"].startswith(
        "https://staging-auth.example.org/partner?code="
    )
    assert body["expires_in"] == 60
    assert ("KVStudents", "KV1") in students
    assert calls["created"][0]["auth_group"] == "KVStudents"
    assert calls["created"][0]["form_data"] == {
        "student_id": "KV1",
        "first_name": "Asha",
        "grade": 10,
    }
    assert calls["batched"] == [(1000, "KVStudents_2026_G10")]


def test_second_login_reuses_student(client, db):
    students, calls = db
    for _ in range(2):
        r = client.post(
            "/partner/login", json={"student_id": "KV1"}, headers={"X-API-Key": KEY}
        )
        assert r.status_code == 200
    assert len(calls["created"]) == 1
    assert len(calls["batched"]) == 1


def test_exchange_gives_session_tokens_for_the_partner_group(client, db):
    r = client.post(
        "/partner/login", json={"student_id": "KV1"}, headers={"X-API-Key": KEY}
    )
    code = code_from(r.json()["redirect_url"])
    r = client.post("/partner/exchange", json={"code": code})
    assert r.status_code == 200, r.text
    tokens = r.json()
    claims = jwt.decode(tokens["access_token"], "test-secret", algorithms=["HS256"])
    assert claims["group"] == "KVStudents"
    assert claims["student_id"] == "KV1"
    assert claims["user_id"] == "1000"
    assert claims["user_validated"] is True
    assert tokens["refresh_token"]


def test_code_is_not_an_access_token(client, db):
    r = client.post(
        "/partner/login", json={"student_id": "KV1"}, headers={"X-API-Key": KEY}
    )
    code = code_from(r.json()["redirect_url"])
    r = client.get("/auth/verify", headers={"Authorization": f"Bearer {code}"})
    assert r.status_code == 401


def test_access_token_is_not_a_code(client, db):
    token = jwt.encode(
        {"sub": "1", "type": "partner_code"}, "test-secret", algorithm="HS256"
    )
    r = client.post("/partner/exchange", json={"code": token})
    assert r.status_code == 401


def test_expired_code(client, db, monkeypatch):
    import datetime

    monkeypatch.setattr(ps, "CODE_TTL", datetime.timedelta(seconds=-1))
    r = client.post(
        "/partner/login", json={"student_id": "KV1"}, headers={"X-API-Key": KEY}
    )
    r = client.post(
        "/partner/exchange", json={"code": code_from(r.json()["redirect_url"])}
    )
    assert r.status_code == 401
    assert r.json()["detail"] == "Login link has expired"


def test_partner_login_off_when_unconfigured(client, db, monkeypatch):
    monkeypatch.setattr(settings, "PARTNER_KEYS", "[]")
    r = client.post(
        "/partner/login", json={"student_id": "KV1"}, headers={"X-API-Key": KEY}
    )
    assert r.status_code == 401
