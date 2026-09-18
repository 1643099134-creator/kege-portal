"""安全：JWT 编解码 + 密码校验"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt
from fastapi import Depends, Header
from loguru import logger

from app.config import settings
from app.core import BizCode, BizException


def create_access_token(extra: Optional[Dict[str, Any]] = None) -> str:
    """签发 access token（默认 24h 过期）"""
    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "sub": "admin",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
        "type": "access",
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise BizException(BizCode.TOKEN_EXPIRED, "token 已过期", http_status=401)
    except jwt.InvalidTokenError as e:
        logger.warning(f"JWT 解析失败: {e}")
        raise BizException(BizCode.UNAUTHORIZED, "token 无效", http_status=401)


def verify_admin_password(password: str) -> bool:
    """校验管理员密码（恒定时间比较）"""
    from hmac import compare_digest
    return compare_digest(password, settings.admin_password)


def get_current_admin(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    """FastAPI 依赖：从 Authorization 头提取 admin 身份"""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise BizException(BizCode.UNAUTHORIZED, "缺少 Authorization 头", http_status=401)
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_token(token)
    if payload.get("sub") != "admin":
        raise BizException(BizCode.FORBIDDEN, "无权限", http_status=403)
    return payload
