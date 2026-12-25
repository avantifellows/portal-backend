"""Session service for business logic without HTTP dependencies."""

import copy

import db_http
from typing import Dict, Any, Optional
from logger_config import get_logger
from routes import session_db_url
from helpers import db_request_token, is_response_valid, safe_get_first_item
from mapping import SESSION_QUERY_PARAMS
from ttl_cache import TTLCache

logger = get_logger()

_sessions = TTLCache(ttl_seconds=60)


def cached_session(session_id: str, load) -> Any:
    """`load()`'s session row, reused for a minute once the session is active.

    A session that is missing or inactive is always looked up again, so one that is
    created or enabled at test time is reachable straight away.
    """
    session = _sessions.get(
        session_id, load, keep=lambda s: isinstance(s, dict) and s.get("is_active")
    )
    return copy.deepcopy(session)


def get_session_by_id(session_id: str) -> Optional[Dict[str, Any]]:
    """Get session by session_id."""
    return cached_session(session_id, lambda: get_session(session_id=session_id))


def get_session(**params) -> Optional[Dict[str, Any]]:
    """Get session with flexible parameters."""
    # Filter out None values and validate against allowed params
    query_params = {
        k: v for k, v in params.items() if v is not None and k in SESSION_QUERY_PARAMS
    }

    logger.info(f"Fetching session with params: {query_params}")

    response = db_http.get(
        session_db_url, params=query_params, headers=db_request_token()
    )

    if is_response_valid(response, "Session API could not fetch the data!"):
        session_data = safe_get_first_item(response.json(), "Session does not exist!")
        logger.info("Successfully retrieved session data")
        return session_data

    return None
