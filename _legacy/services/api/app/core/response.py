"""统一响应壳与异常"""
import time
import uuid
from typing import Any, Generic, Optional, TypeVar

from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

T = TypeVar("T")


class BizException(HTTPException):
    """业务异常：自动套响应壳"""

    def __init__(
        self,
        code: int,
        msg: str,
        http_status: int = status.HTTP_400_BAD_REQUEST,
        data: Any = None,
    ):
        super().__init__(status_code=http_status, detail=msg)
        self.biz_code = code
        self.biz_msg = msg
        self.biz_data = data


class Ok(BaseModel, Generic[T]):
    code: int = Field(default=0, description="0=成功")
    msg: str = Field(default="ok")
    data: Optional[T] = None
    trace_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])


def ok(data: Any = None, msg: str = "ok") -> dict:
    return {
        "code": 0,
        "msg": msg,
        "data": data,
        "trace_id": uuid.uuid4().hex[:16],
    }


def err(code: int, msg: str, http_status: int = 400, data: Any = None) -> JSONResponse:
    return JSONResponse(
        status_code=http_status,
        content={
            "code": code,
            "msg": msg,
            "data": data,
            "trace_id": uuid.uuid4().hex[:16],
            "ts": int(time.time()),
        },
    )


# 业务码规范
class BizCode:
    OK = 0
    PARAM_ERROR = 40001
    UNAUTHORIZED = 40101
    TOKEN_EXPIRED = 40102
    FORBIDDEN = 40301
    NOT_FOUND = 40401
    CONFLICT = 40901
    INTERNAL = 50001
