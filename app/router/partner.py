from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from services.partner_service import exchange_code, partner_login

router = APIRouter(prefix="/partner", tags=["Partner"])


class PartnerLoginRequest(BaseModel):
    student_id: str = Field(min_length=1, max_length=64)
    first_name: Optional[str] = Field(default=None, max_length=255)
    last_name: Optional[str] = Field(default=None, max_length=255)
    grade: Optional[int] = Field(default=None, ge=1, le=13)

    model_config = ConfigDict(extra="forbid")


class PartnerExchangeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=4096)

    model_config = ConfigDict(extra="forbid")


@router.post("/login")
async def login(
    payload: PartnerLoginRequest,
    x_api_key: Optional[str] = Header(default=None),
):
    """Called by the partner's server (never a browser) to log one student in.

    Returns a one-time `redirect_url` (valid 60 seconds) to send the student's
    browser to. The auth group comes from the API key.
    """
    student = payload.model_dump()
    student["student_id"] = student["student_id"].strip()
    if not student["student_id"]:
        raise HTTPException(status_code=422, detail="student_id is required")
    return await run_in_threadpool(partner_login, x_api_key, student)


@router.post("/exchange")
async def exchange(payload: PartnerExchangeRequest):
    """Called by the portal page at `redirect_url`: swaps the code for session tokens."""
    return await run_in_threadpool(exchange_code, payload.code)
