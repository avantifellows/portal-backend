from fastapi import APIRouter, Request
from models import AuthGroupResponse
from helpers import validate_and_build_query_params
from mapping import AUTH_GROUP_QUERY_PARAMS
from services import auth_group_service

router = APIRouter(prefix="/auth-group", tags=["Auth-Group"])


@router.get("/", response_model=AuthGroupResponse)
def get_auth_group(request: Request):
    query_params = validate_and_build_query_params(
        request.query_params, AUTH_GROUP_QUERY_PARAMS
    )
    return auth_group_service.get_auth_group(**query_params)
