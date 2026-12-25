import threading
import time

import anyio.to_thread
import httpx
import pytest

from main import app
from router import auth, sashakt, user_session


def test_verify_and_refresh(client, bearer):
    assert client.get("/auth/verify", headers=bearer()).json()["id"] == "42"
    launch = client.get("/auth/verify", headers=bearer(mode="launch"))
    assert launch.json()["data"]["session_mode"] == "launch"

    fresh = client.post("/auth/refresh-token", headers=bearer("refresh_token")).json()
    headers = {"Authorization": f"Bearer {fresh['access_token']}"}
    assert client.get("/auth/verify", headers=headers).status_code == 200
    assert client.post("/auth/refresh-token", headers=bearer()).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.get("/auth/verify", headers=bad).status_code == 401


def test_launch_token_from_session_only(client, bearer, monkeypatch):
    sent = []
    monkeypatch.setattr(auth.sqs_service, "send_message", sent.append)
    body = {"audience": "quiz", "source": "gurukul-tests", "target": "abc"}

    ok = client.post("/auth/launch-token", json=body, headers=bearer())
    assert ok.status_code == 200
    assert (sent[0].user_id, sent[0].platform_id) == ("42", "abc")

    for headers in (bearer(mode="launch"), bearer("refresh_token")):
        denied = client.post("/auth/launch-token", json=body, headers=headers)
        assert denied.status_code == 401


def test_send_message_uses_the_session_student(client, bearer, monkeypatch):
    sent = []
    monkeypatch.setattr(user_session.sqs_service, "send_message", sent.append)
    body = dict.fromkeys(
        ["type", "platform", "platform_id", "auth_type", "auth_group", "user_type"], "x"
    )
    body.update(user_id="someone-else", session_id="s")
    client.post("/user-session/send-message", json=body, headers=bearer())
    assert sent[0].user_id == "42"


def test_sashakt_launch_uses_the_session_student(client, bearer, monkeypatch):
    launched = []
    monkeypatch.setattr(
        sashakt, "create_sashakt_launch", lambda d: launched.append(d) or {}
    )
    body = {"user_id": "someone-else", "test_link_uuid": "t"}

    assert client.post("/sashakt/launch", json=body).status_code in (401, 403)
    assert (
        client.post(
            "/sashakt/launch", json=body, headers=bearer(user_validated=False)
        ).status_code
        == 401
    )
    assert launched == []

    assert (
        client.post("/sashakt/launch", json=body, headers=bearer()).status_code == 200
    )
    assert client.post(
        "/sashakt/launch", json={"test_link_uuid": "t"}, headers=bearer()
    ).is_success
    testing = bearer(user_validated=False, group="AFTesting")
    assert client.post("/sashakt/launch", json=body, headers=testing).is_success
    assert {d["user_id"] for d in launched} == {"42"}


def test_abtest_only_serves_ab_tests(client):
    assert client.get("/abtest/", params={"id": "../abtests/1"}).status_code == 404


@pytest.mark.asyncio
async def test_token_checks_do_not_wait_for_slow_logins(db, bearer):
    """With every thread stuck on db-service, health and token checks still answer."""
    release = threading.Event()
    db.answers["/session"] = lambda _: release.wait(20) and []
    limit = int(anyio.to_thread.current_default_thread_limiter().total_tokens)

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        async with anyio.create_task_group() as tg:
            for i in range(limit + 10):
                tg.start_soon(c.get, f"/session-occurrence/?session_id=s{i}")
            while db.count("/session") < limit:
                await anyio.sleep(0.01)
            start = time.monotonic()
            assert (await c.get("/health")).status_code == 200
            assert (await c.get("/auth/verify", headers=bearer())).status_code == 200
            body = {"audience": "quiz"}
            launch = await c.post("/auth/launch-token", json=body, headers=bearer())
            assert launch.status_code == 200
            refresh = bearer("refresh_token")
            assert (await c.post("/auth/refresh-token", headers=refresh)).is_success
            assert time.monotonic() - start < 2
            release.set()
