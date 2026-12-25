"""Limits how many different birth dates can be tried on one account.

Counts live in DynamoDB because every worker and task has to see the same number.
Off when LOGIN_ATTEMPTS_TABLE is unset, and any DynamoDB problem lets the login through.
To unlock a student, delete their item for today: id = "<user_id>:<YYYY-MM-DD>" (IST).
"""

import datetime
import hashlib
import hmac
import re
import time

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from logger_config import get_logger
from settings import settings

logger = get_logger()

MAX_DATES_PER_HOUR = 10
MAX_DATES_PER_DAY = 20
DAY_SECONDS = 24 * 60 * 60
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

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


def _digest(date_of_birth: str) -> str:
    return hmac.new(
        settings.authjwt_secret_key.encode(), date_of_birth.encode(), hashlib.sha256
    ).hexdigest()[:16]


def too_many_dates(user_id, date_of_birth) -> bool:
    """Count this try, and say whether the account is already at its limit.

    Counting and checking are one write, so parallel tries can't slip past, and the
    right date counts too. Dates are kept as a set, so retyping one counts once.
    """
    if not settings.LOGIN_ATTEMPTS_TABLE or not user_id:
        return False
    if not DATE.fullmatch(str(date_of_birth)):
        return False  # can't match any account, so it isn't a guess
    now = time.time()
    ist = datetime.datetime.fromtimestamp(now, IST)
    try:
        _get_table().update_item(
            Key={"id": f"{user_id}:{ist:%Y-%m-%d}"},
            UpdateExpression="ADD #day :date, #hour :date SET expires_at = :expires",
            ConditionExpression=(
                "(attribute_not_exists(#hour) OR size(#hour) < :per_hour) AND "
                "(attribute_not_exists(#day) OR size(#day) < :per_day)"
            ),
            ExpressionAttributeNames={"#day": "day", "#hour": f"hour_{ist:%H}"},
            ExpressionAttributeValues={
                ":date": {_digest(date_of_birth)},
                ":expires": int(now) + 2 * DAY_SECONDS,
                ":per_hour": MAX_DATES_PER_HOUR,
                ":per_day": MAX_DATES_PER_DAY,
            },
        )
        return False
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return True
        logger.warning(f"event=login_attempts error={e.response['Error']['Code']}")
    except Exception as e:
        logger.warning(f"event=login_attempts error={type(e).__name__}")
    return False
