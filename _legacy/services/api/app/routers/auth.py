"""鉴权：单密码登录"""
from fastapi import APIRouter
from loguru import logger
from pydantic import BaseModel, Field

from app.core import BizCode, BizException, ok
from app.security import create_access_token, verify_admin_password

router = APIRouter()


class LoginIn(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="秒")


@router.post("/login", response_model=None, summary="管理员登录")
async def login(body: LoginIn):
    if not verify_admin_password(body.password):
        logger.warning("登录失败：密码错误")
        raise BizException(BizCode.UNAUTHORIZED, "密码错误", http_status=401)
    token = create_access_token()
    return ok(
        data={
            "access_token": token,
            "token_type": "bearer",
            "expires_in": 24 * 3600,
        }
    )
