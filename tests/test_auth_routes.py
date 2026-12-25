import threading
import time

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


def test_launch_is_not_held_up_by_attendance_logging(client, bearer, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(
        auth.sqs_service, "send_message", lambda _: release.wait(timeout=10)
    )
    monkeypatch.setattr(auth, "LAUNCH_LOG_WAIT_SECONDS", 0.2)
    body = {"audience": "quiz", "source": "gurukul-tests", "target": "abc"}
    started = time.monotonic()
    try:
        # more launches than logging threads, so later ones only ever queue
        for _ in range(10):
            ok = client.post("/auth/launch-token", json=body, headers=bearer())
            assert ok.status_code == 200 and ok.json()["access_token"]
        assert time.monotonic() - started < 5
    finally:
        release.set()
