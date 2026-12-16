"""Partner login: a trusted partner's server vouches for one of its students.

The partner (for example Kendriya Vidyalaya) logs the student in on its own
site, then its server calls `POST /partner/login` with its API key and the
student's id. The key decides the auth group, never the request body, so a
partner can only ever log students into its own group.

We find the student in that group (or create them on first login), and return
a one-time code inside a portal link. The student's browser follows the link;
the portal swaps the code for the normal session tokens (`POST
/partner/exchange`) and opens Gurukul. The API key never reaches a browser,
and the long-lived tokens never appear in a URL.

Partners are configured in the `PARTNER_KEYS` environment variable, a JSON
list. Only the SHA-256 of each key is stored:

    [{"name": "KV", "auth_group": "KVStudents",
      "key_sha256": "<hex>", "batch_id": "<optional default batch>"}]
"""

import datetime
import hashlib
import hmac
import json
import secrets
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import jwt
from fastapi import HTTPException

from logger_config import get_logger
from services.group_user_service import create_batch_user_record
from services.student_service import (
    create_student,
    get_students,
    normalize_student_record,
)
from services.token_service import ALGORITHM, tokens_for_record
from settings import settings

logger = get_logger()

CODE_TTL = datetime.timedelta(seconds=60)
CODE_TYPE = "partner_code"
# Codes are signed with a key derived from JWT_SECRET_KEY, so a code can never
# pass as an access token (verify_jwt uses the plain key) and an access token
# can never pass as a code.
CODE_KEY_SUFFIX = "|partner-code"


def _partners() -> List[Dict[str, Any]]:
    raw = settings.PARTNER_KEYS or "[]"
    try:
        partners = json.loads(raw)
    except ValueError:
        logger.error("PARTNER_KEYS is not valid JSON; partner login is disabled")
        return []
    if not isinstance(partners, list):
        logger.error("PARTNER_KEYS must be a JSON list; partner login is disabled")
        return []
    return [
        p
        for p in partners
        if isinstance(p, dict)
        and p.get("name")
        and p.get("auth_group")
        and p.get("key_sha256")
    ]


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def partner_for_key(api_key: Optional[str]) -> Dict[str, Any]:
    """The partner that owns this API key, or 401."""
    if not api_key:
        raise HTTPException(status_code=401, detail="Missing API key")
    digest = hash_api_key(api_key)
    match = None
    # Compare against every partner so the time taken does not depend on which matched.
    for partner in _partners():
        if hmac.compare_digest(digest, str(partner["key_sha256"]).lower()):
            match = partner
    if match is None:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return match


def _code_secret() -> str:
    if not settings.authjwt_secret_key:
        raise HTTPException(status_code=500, detail="Partner login is not configured")
    return settings.authjwt_secret_key + CODE_KEY_SUFFIX


def _find_student(student_id: str, auth_group: str) -> Dict[str, Any]:
    return normalize_student_record(
        get_students(student_id=student_id, auth_group=auth_group)
    )


def find_or_create_student(
    partner: Dict[str, Any], student: Dict[str, Any]
) -> Dict[str, Any]:
    """The student's record in the partner's auth group, creating it if new."""
    auth_group = partner["auth_group"]
    student_id = student["student_id"]

    record = _find_student(student_id, auth_group)
    if record:
        return record

    form_data = {"student_id": student_id}
    for key in ("first_name", "last_name", "grade"):
        if student.get(key) not in (None, ""):
            form_data[key] = student[key]

    logger.info(f"Partner {partner['name']}: creating student {student_id}")
    create_student(
        {"form_data": form_data, "id_generation": False, "auth_group": auth_group}
    )
    record = _find_student(student_id, auth_group)
    if not record:
        raise HTTPException(status_code=500, detail="Could not create the student")

    batch_id = partner.get("batch_id")
    if batch_id:
        try:
            create_batch_user_record(record, batch_id)
        except Exception as e:
            # The student can still log in; they just see no batch sessions yet.
            logger.error(
                f"Partner {partner['name']}: could not add {student_id} to {batch_id}: {e}"
            )
    return record


def issue_login_code(partner: Dict[str, Any], record: Dict[str, Any]) -> str:
    user = record.get("user") if isinstance(record.get("user"), dict) else {}
    user_id = record.get("user_id") or user.get("id")
    if not user_id:
        raise HTTPException(status_code=500, detail="Student has no user id")
    now = datetime.datetime.utcnow()
    payload = {
        "type": CODE_TYPE,
        "partner": partner["name"],
        "auth_group": partner["auth_group"],
        "student_id": str(record.get("student_id")),
        "user_id": str(user_id),
        "iat": now,
        "exp": now + CODE_TTL,
        "jti": secrets.token_urlsafe(16),
    }
    return jwt.encode(payload, _code_secret(), algorithm=ALGORITHM)


def build_redirect_url(code: str) -> str:
    base = (settings.PORTAL_FRONTEND_URL or "").rstrip("/")
    if not base:
        raise HTTPException(status_code=500, detail="Partner login is not configured")
    return f"{base}/partner?{urlencode({'code': code})}"


def partner_login(api_key: Optional[str], student: Dict[str, Any]) -> Dict[str, Any]:
    partner = partner_for_key(api_key)
    record = find_or_create_student(partner, student)
    code = issue_login_code(partner, record)
    logger.info(f"Partner {partner['name']}: login code for {student['student_id']}")
    return {
        "redirect_url": build_redirect_url(code),
        "expires_in": int(CODE_TTL.total_seconds()),
    }


def exchange_code(code: str) -> Dict[str, Any]:
    """Swap a login code for session tokens. The student is re-read, not trusted from the code."""
    try:
        claims = jwt.decode(code, _code_secret(), algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Login link has expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid login link")
    if claims.get("type") != CODE_TYPE:
        raise HTTPException(status_code=401, detail="Invalid login link")

    auth_group = claims["auth_group"]
    record = _find_student(claims["student_id"], auth_group)
    user = record.get("user") if isinstance(record.get("user"), dict) else {}
    if not record or str(record.get("user_id") or user.get("id")) != claims["user_id"]:
        raise HTTPException(status_code=401, detail="Invalid login link")

    identifiers = {
        "student_id": str(record.get("student_id")),
        "user_id": claims["user_id"],
    }
    if record.get("apaar_id"):
        identifiers["apaar_id"] = str(record["apaar_id"])
    tokens = tokens_for_record(record, "student", identifiers, auth_group)
    if not tokens:
        raise HTTPException(status_code=500, detail="Could not issue session tokens")
    return {**tokens, "group": auth_group, "user_id": claims["user_id"]}
