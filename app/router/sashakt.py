from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from router.auth import require_session, session_user_id
from services.sashakt_service import create_sashakt_launch
from services.token_service import is_launch_allowed

router = APIRouter(prefix="/sashakt", tags=["Sashakt"])


class SashaktLaunchRequest(BaseModel):
    # Older clients still send this; the student is taken from the token.
    user_id: Optional[str] = None
    test_link_uuid: Optional[str] = None
    redirect_id: Optional[str] = None
    device_info: Optional[str] = None

    class Config:
        extra = "forbid"


@router.post("/launch")
def launch_sashakt_test(
    payload: SashaktLaunchRequest, session: dict = Depends(require_session)
):
    if not is_launch_allowed(session):
        raise HTTPException(status_code=401, detail="Session not validated")
    return create_sashakt_launch(
        {**payload.dict(exclude_none=True), "user_id": session_user_id(session)}
    )
