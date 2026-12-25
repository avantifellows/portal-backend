import logging
from concurrent.futures import ThreadPoolExecutor

import boto3
import pytest
from moto import mock_aws

from services import login_attempts
from settings import settings

GROUP = {"id": 3, "name": "EnableStudents", "input_schema": {"auth_type": "ID,DOB"}}
STUDENT = {
    "id": 1,
    "student_id": "111",
    "user": {"id": 42, "date_of_birth": "2009-08-09"},
}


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
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "test")
    with mock_aws():
        made = boto3.resource("dynamodb", region_name="ap-south-1").create_table(
            TableName="t",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        monkeypatch.setattr(settings, "LOGIN_ATTEMPTS_TABLE", "t")
        monkeypatch.setattr(login_attempts, "_table", None)
        yield made


@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000 // 86400 * 86400 - 19800]  # midnight IST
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


def test_parallel_tries_cannot_pass_the_limit(table, clock):
    dates = [f"2009-{m:02}-{d:02}" for m in range(1, 4) for d in range(1, 11)]
    with ThreadPoolExecutor(30) as pool:
        blocked = list(pool.map(lambda d: login_attempts.too_many_dates(42, d), dates))
    assert blocked.count(False) == login_attempts.MAX_DATES_PER_HOUR


def test_nonsense_dates_do_not_use_up_tries(login, table, clock):
    for i in range(30):
        login(f"junk{i}")
    assert login("2009-08-09")["is_valid"]


def test_stored_row_and_unlocking(login, table, clock):
    for day in range(10, 20):
        login(f"2009-01-{day}")
    assert login("2009-08-09")["too_many_attempts"]

    (row,) = table.scan()["Items"]
    assert row["id"] == "42:2027-01-15" and row["expires_at"] == clock[0] + 172800
    assert "2009" not in str(row)

    table.delete_item(Key={"id": row["id"]})
    assert login("2009-08-09")["is_valid"]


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
