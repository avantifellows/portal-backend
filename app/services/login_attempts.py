"""Limits how many different wrong birth dates can be tried on one account.

Counts live in DynamoDB because every worker and task has to see the same number.
Off when LOGIN_ATTEMPTS_TABLE is unset, and any DynamoDB problem lets the login through.
"""

import hashlib
import hmac
import time

import boto3
from botocore.config import Config

from logger_config import get_logger
from settings import settings

logger = get_logger()

MAX_WRONG_DATES_PER_HOUR = 10
MAX_WRONG_DATES_PER_DAY = 20
DAY_SECONDS = 24 * 60 * 60

_table = None


def _get_table():
    global _table
    if _table is None:
        _table = boto3.resource(
            "dynamodb",
            region_name="ap-south-1",
            config=Config(
                connect_timeout=0.5,
                read_timeout=0.5,
                retries={"total_max_attempts": 1},
                max_pool_connections=50,
            ),
        ).Table(settings.LOGIN_ATTEMPTS_TABLE)
    return _table


def _digest(value: str) -> str:
    return hmac.new(
        settings.authjwt_secret_key.encode(), value.encode(), hashlib.sha256
    ).hexdigest()


def _key(user_id, now: float) -> dict:
    return {"id": f"{_digest(f'login:{user_id}')}:{int(now // DAY_SECONDS)}"}


def _hour_field(now: float) -> str:
    return f"hour_{int(now // 3600) % 24}"


def too_many_wrong_dates(user_id) -> bool:
    if not settings.LOGIN_ATTEMPTS_TABLE or not user_id:
        return False
    now = time.time()
    try:
        item = _get_table().get_item(Key=_key(user_id, now)).get("Item") or {}
        return (
            len(item.get(_hour_field(now)) or ()) >= MAX_WRONG_DATES_PER_HOUR
            or len(item.get("day") or ()) >= MAX_WRONG_DATES_PER_DAY
        )
    except Exception as e:
        logger.warning(f"event=login_attempts op=check error={type(e).__name__}")
        return False


def record_wrong_date(user_id, date_of_birth) -> None:
    if not settings.LOGIN_ATTEMPTS_TABLE or not user_id or not date_of_birth:
        return
    now = time.time()
    try:
        # Sets, so retyping the same wrong date counts once.
        _get_table().update_item(
            Key=_key(user_id, now),
            UpdateExpression="ADD #day :d, #hour :d SET expires_at = :e",
            ExpressionAttributeNames={"#day": "day", "#hour": _hour_field(now)},
            ExpressionAttributeValues={
                ":d": {_digest(f"date:{date_of_birth}")[:16]},
                ":e": int(now) + 2 * DAY_SECONDS,
            },
        )
    except Exception as e:
        logger.warning(f"event=login_attempts op=record error={type(e).__name__}")
