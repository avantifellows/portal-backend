"""Auth Group service for business logic without HTTP dependencies."""

import copy

import db_http
from typing import Dict, Any, Optional
from logger_config import get_logger
from routes import auth_group_db_url, group_session_db_url
from helpers import db_request_token, is_response_valid, safe_get_first_item
from mapping import AUTH_GROUP_QUERY_PARAMS
from ttl_cache import TTLCache

logger = get_logger()

_groups = TTLCache(ttl_seconds=300)
_session_groups = TTLCache(ttl_seconds=60)


def get_auth_group_for_session(session_id: str) -> Optional[Dict[str, Any]]:
    """The auth group a session belongs to, or None when it cannot be resolved."""
    try:
        data = fetch_session_auth_group(session_id)
        return data if isinstance(data, dict) and data.get("id") is not None else None
    except Exception as e:
        logger.warning(f"Could not resolve auth group for session {session_id}: {e}")
        return None


def fetch_session_auth_group(session_id: str) -> Any:
    """db-service's answer for a session's auth group; raises when it fails."""

    def load():
        response = db_http.get(
            group_session_db_url + "/session-auth-group",
            params={"session_id": session_id},
            headers=db_request_token(),
        )
        is_response_valid(response, "Group Session API could not fetch the data!")
        return response.json()

    return copy.deepcopy(_session_groups.get(session_id, load))


def get_auth_group_by_name(name: str) -> Optional[Dict[str, Any]]:
    """Get auth group by name."""
    return get_auth_group(name=name)


def get_auth_group_by_id(auth_group_id: str) -> Optional[Dict[str, Any]]:
    """Get auth group by ID."""
    return get_auth_group(id=auth_group_id)


def get_auth_group(**params) -> Optional[Dict[str, Any]]:
    """Get auth group with flexible parameters."""
    # Filter out None values and validate against allowed params
    query_params = {
        k: v
        for k, v in params.items()
        if v is not None and k in AUTH_GROUP_QUERY_PARAMS
    }

    def load():
        logger.info(f"Fetching auth group with params: {query_params}")
        response = db_http.get(
            auth_group_db_url, params=query_params, headers=db_request_token()
        )
        is_response_valid(response, "Auth Group API could not fetch the data!")
        return safe_get_first_item(response.json(), "Auth Group does not exist!")

    key = tuple(sorted((k, str(v)) for k, v in query_params.items()))
    return copy.deepcopy(_groups.get(key, load))
