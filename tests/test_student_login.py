import logging

import pytest

GROUP = {"id": 3, "name": "EnableStudents", "input_schema": {"auth_type": "ID,DOB"}}
STUDENT = {
    "id": 1,
    "student_id": "111",
    "user": {"id": 42, "date_of_birth": "2009-08-09"},
}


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


def test_login(login):
    ok = login("2009-08-09")
    assert ok["is_valid"] and ok["user_id"] == "42" and ok["access_token"]
    assert login("2009-08-10") == {"is_valid": False}
    assert login(None) == {"is_valid": False}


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
