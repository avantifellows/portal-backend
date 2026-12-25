import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

import ttl_cache
from conftest import Response
from services.school_service import get_dependant_field_mapping_for_auth_group
from ttl_cache import TTLCache

GROUP = {"id": 3, "name": "EnableStudents", "input_schema": {"auth_type": "ID,DOB"}}
SESSION = {"id": 9, "session_id": "s1", "is_active": True, "platform": "quiz"}


def test_concurrent_misses_share_one_load():
    cache, loads = TTLCache(60), []

    def load():
        loads.append(1)
        time.sleep(0.1)
        return "v"

    with ThreadPoolExecutor(20) as pool:
        got = list(pool.map(lambda _: cache.get("k", load), range(20)))
    assert got == ["v"] * 20 and len(loads) == 1


def test_expiry_misses_and_errors_are_not_kept():
    cache = TTLCache(0.05)
    assert cache.get("k", lambda: 1) == 1
    assert cache.get("k", lambda: 2) == 1
    time.sleep(0.06)
    assert cache.get("k", lambda: 2) == 2

    assert cache.get("none", lambda: None) is None
    assert cache.get("none", lambda: 5) == 5

    with pytest.raises(ValueError):
        cache.get("err", lambda: int("x"))
    assert cache.get("err", lambda: 7) == 7


def test_waiting_threads_get_the_loaders_error():
    cache, started = TTLCache(60), threading.Event()

    def load():
        started.set()
        time.sleep(0.1)
        raise RuntimeError("down")

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(cache.get, "k", load)
        started.wait()
        second = pool.submit(cache.get, "k", lambda: "never")
        for f in (first, second):
            with pytest.raises(RuntimeError):
                f.result()


def test_old_value_is_used_while_db_service_fails(monkeypatch):
    def fail(status):
        def load():
            raise HTTPException(status_code=status, detail="x")

        return load

    cache = TTLCache(0.01)
    cache.get("k", lambda: "old")
    time.sleep(0.02)
    assert cache.get("k", fail(500)) == "old"
    assert cache.get("k", lambda: "new") == "new"

    time.sleep(0.02)
    with pytest.raises(HTTPException):
        cache.get("k", fail(404))
    with pytest.raises(HTTPException):
        cache.get("k", fail(500))

    cache.get("k", lambda: "old")
    monkeypatch.setattr(ttl_cache, "STALE_SECONDS", 0)
    time.sleep(0.02)
    with pytest.raises(HTTPException):
        cache.get("k", fail(500))


def test_nobody_waits_for_a_slow_reload():
    cache, started, finish = TTLCache(0.01), threading.Event(), threading.Event()
    cache.get("k", lambda: "old")
    time.sleep(0.02)

    def slow():
        started.set()
        finish.wait(5)
        return "new"

    with ThreadPoolExecutor(1) as pool:
        reload = pool.submit(cache.get, "k", slow)
        started.wait()
        assert cache.get("k", lambda: "never") == "old"
        finish.set()
        assert reload.result() == "new"


def test_a_session_switched_off_is_not_served_again():
    cache = TTLCache(0.01)
    cache.get("k", lambda: "on")
    time.sleep(0.02)
    assert cache.get("k", lambda: None) is None
    with pytest.raises(ValueError):
        cache.get("k", lambda: int("x"))


def test_auth_group_lookups(client, db):
    db.answers["/auth-group"] = [GROUP]
    db.answers["/group-session/session-auth-group"] = GROUP
    for _ in range(3):
        assert (
            client.get("/auth-group/", params={"name": "EnableStudents"}).json()["id"]
            == 3
        )
        assert client.get("/session-group/s1").json()["name"] == "EnableStudents"
    assert db.count("/auth-group") == 1
    assert db.count("/group-session/session-auth-group") == 1


def test_auth_group_errors_are_not_cached(client, db):
    db.answers["/auth-group"] = Response("boom", 500)
    assert client.get("/auth-group/", params={"id": "3"}).status_code == 500
    db.answers["/auth-group"] = []
    assert client.get("/auth-group/", params={"id": "3"}).status_code == 404
    db.answers["/auth-group"] = [GROUP]
    assert client.get("/auth-group/", params={"id": "3"}).status_code == 200


def test_session_is_reused_but_open_check_is_not(client, db):
    url = "/session-occurrence/?session_id=s1"
    assert client.get(url).status_code == 404

    db.answers["/session"] = [{**SESSION, "is_active": False}]
    db.answers["/session-occurrence"] = [{"id": 77}]
    assert client.get(url).json()["is_session_open"] is False

    db.answers["/session"] = [SESSION]
    body = client.get(url).json()
    assert (body["is_session_open"], body["session_occurrence_id"]) == (True, 77)

    lookups = db.count("/session")
    db.answers["/session-occurrence"] = []
    body = client.get(url).json()
    assert body["is_session_open"] is False and body["session_occurrence_id"] is None
    assert db.count("/session") == lookups


def test_live_class_still_opens_early(client, db):
    db.answers["/session"] = [{**SESSION, "platform": "meet"}]
    db.answers["/session-occurrence"] = [{"id": 1}]
    client.get("/session-occurrence/?session_id=s1")
    params = db.calls[-1][1]
    assert "start_time_lte" in params and "is_start_time" not in params


def test_school_list_is_fetched_once(db):
    db.answers["/school"] = [
        {"name": "A", "district": "Shimla", "state": "Himachal Pradesh"}
    ]
    first = get_dependant_field_mapping_for_auth_group("HimachalStudents")
    second = get_dependant_field_mapping_for_auth_group("HimachalStudents")
    assert first == second and db.count("/school") == 1
