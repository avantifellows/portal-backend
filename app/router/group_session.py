from fastapi import APIRouter
from helpers import is_response_empty
from services.auth_group_service import fetch_session_auth_group


router = APIRouter(prefix="/session-group", tags=["Session-Group"])


@router.get("/{session_id}")
def get_group_for_session(session_id: str):
    auth_group_data = is_response_empty(
        fetch_session_auth_group(session_id), True, "Auth group data does not exist!"
    )
    if auth_group_data:
        return auth_group_data
