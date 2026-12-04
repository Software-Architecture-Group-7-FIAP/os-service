from fastapi import APIRouter

from os_service.api.deps import AuthDep, CurrentUser
from os_service.api.schemas import LoginIn, TokenOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, auth: AuthDep) -> TokenOut:
    return TokenOut(access_token=auth.login(body.username, body.password))


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
