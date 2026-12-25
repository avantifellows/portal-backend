import logging

import pytest

from services import login_attempts
from settings import settings

GROUP = {"id": 3, "name": "EnableStudents", "input_schema": {"auth_type": "ID,DOB"}}
STUDENT = {
    "id": 1,
    "student_id": "111",
    "user": {"id": 42, "date_of_birth": "2009-08-09"},
}


class FakeTable:
    def __init__(self):
        self.items = {}

    def get_item(self, Key):
        item = self.items.get(Key["id"])
        return {"Item": item} if item else {}

    def update_item(
        self,
        Key,
        UpdateExpression,
        ExpressionAttributeNames,
        ExpressionAttributeValues,
    ):
        item = self.items.setdefault(Key["id"], {})
        for name in ExpressionAttributeNames.values():
            item.setdefault(name, set()).update(ExpressionAttributeValues[":d"])


class BrokenTable:
    def __getattr__(self, _):
        raise RuntimeError("dynamodb down")


@pytest.fixture
def login(client, db):
    db.answers["/auth-group"] = [GROUP]
    db.answers["/student"] = lambda p: (
        [STUDENT] if p.get("student_id") == "111" or p.get("apaar_id") == "222" else []
    )

    def go(dob, student_id="111"):
        params = {"student_id": student_id, "auth_group": "EnableStudents"}
        if dob:
            params["date_of_birth"] = dob
        response = client.get("/student/verify", params=params)
        assert response.status_code == 200
        return response.json()

    return go


@pytest.fixture
def table(monkeypatch):
    fake = FakeTable()
    monkeypatch.setattr(settings, "LOGIN_ATTEMPTS_TABLE", "t")
    monkeypatch.setattr(login_attempts, "_get_table", lambda: fake)
    return fake


@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000 // 86400 * 86400]
    monkeypatch.setattr(login_attempts.time, "time", lambda: now[0])
    return now


def test_login(login):
    ok = login("2009-08-09")
    assert ok["is_valid"] and ok["user_id"] == "42" and ok["access_token"]
    assert login("2009-08-10") == {"is_valid": False}
    assert login(None) == {"is_valid": False}


def test_wrong_dates_are_limited_per_hour(login, table, clock):
    for day in range(10, 20):
        assert login(f"2009-01-{day}") == {"is_valid": False}
    blocked = login("2009-08-09")
    assert blocked == {"is_valid": False, "too_many_attempts": True}
    # the same student under their other id is the same account
    assert login("2009-08-09", student_id="222")["is_valid"] is False
    clock[0] += 3600
    assert login("2009-08-09")["is_valid"]


def test_wrong_dates_are_limited_per_day(login, table, clock):
    for hour in range(4):
        for i in range(5):
            assert "too_many_attempts" not in login(f"2009-0{hour + 1}-1{i}")
        clock[0] += 3600
    assert login("2009-08-09")["too_many_attempts"]
    clock[0] += 86400
    assert login("2009-08-09")["is_valid"]


def test_retyping_one_wrong_date_never_blocks(login, table, clock):
    for _ in range(50):
        login("2009-08-10")
    assert login("2009-08-09")["is_valid"]


def test_table_holds_no_ids_or_dates(login, table, clock):
    login("2009-08-10")
    assert "42:" not in str(table.items) and "2009" not in str(table.items)


def test_login_works_when_the_table_is_down(login, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_ATTEMPTS_TABLE", "t")
    monkeypatch.setattr(login_attempts, "_get_table", lambda: BrokenTable())
    assert login("2009-08-10") == {"is_valid": False}
    assert login("2009-08-09")["is_valid"]


def test_logs_hide_personal_details(login, client, caplog):
    logger = logging.getLogger("portalbackendlogger")
    logger.addHandler(caplog.handler)
    try:
        login("2009-08-09")
        login("2009-08-10")
        client.get("/student/verify", params={"phone": "9876543210", "otp": "123456"})
    finally:
        logger.removeHandler(caplog.handler)
    assert "path=/student/verify" in caplog.text
    for secret in ("2009-08", "123456"):
        assert secret not in caplog.text
