"""FastAPI 入口（M0-M3：/healthz、公开读、鉴权）"""
import time
from contextlib import asynccontextmanager
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.core import BizCode, BizException
from app.database import ping as db_ping
from app.mcp_server import mcp as mcp_server
from app.routers import admin, auth, dashboard, materials

# MCP 会话管理器（streamable HTTP 需要，挂载后必须手动接管其生命周期）
mcp_app = mcp_server.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"{settings.app_name} v{settings.app_version} 启动 [{settings.app_env}]")
    async with mcp_server.session_manager.run():
        yield
    logger.info("关闭中…")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="凯格项目资料总看板 - 后端 API",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# MCP 连接器令牌校验（/mcp 路径）
class McpTokenMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Any]]):
        if request.url.path.startswith("/mcp"):
            if not settings.mcp_token:
                return JSONResponse(status_code=503, content={"error": "MCP 未配置令牌（.env 设置 MCP_TOKEN）"})
            token = request.query_params.get("token") or ""
            if not token:
                auth = request.headers.get("authorization", "")
                token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            if token != settings.mcp_token:
                return JSONResponse(status_code=401, content={"error": "MCP 令牌无效"})
        return await call_next(request)


app.add_middleware(McpTokenMiddleware)


# 全局异常兜底
@app.exception_handler(BizException)
async def biz_exception_handler(request: Request, exc: BizException):
    """业务异常统一套响应壳（409 版本冲突、404、401 等前端可读 code）"""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.biz_code,
            "msg": exc.biz_msg,
            "data": exc.biz_data,
            "trace_id": request.headers.get("X-Request-ID", ""),
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    logger.exception(f"未捕获异常: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "code": BizCode.INTERNAL,
            "msg": "服务器内部错误",
            "data": None,
            "trace_id": request.headers.get("X-Request-ID", ""),
        },
    )


# 请求日志中间件
@app.middleware("http")
async def log_request(request: Request, call_next: Callable[[Request], Awaitable[Any]]):
    start = time.time()
    response = await call_next(request)
    latency_ms = (time.time() - start) * 1000
    logger.info(
        f"{request.method} {request.url.path} -> {response.status_code} ({latency_ms:.0f}ms)"
    )
    response.headers["X-Response-Time"] = f"{latency_ms:.0f}ms"
    return response


# 探活
@app.get("/healthz", tags=["运维"])
async def healthz():
    return {"status": "ok", "ts": int(time.time())}


@app.get("/readyz", tags=["运维"])
async def readyz():
    checks = {"db": False}
    try:
        await db_ping()
        checks["db"] = True
    except Exception as e:
        logger.warning(f"DB ping 失败: {e}")
    return {
        "status": "ok" if all(checks.values()) else "degraded",
        "checks": checks,
    }


@app.get("/", tags=["运维"])
async def root():
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "env": settings.app_env,
        "docs": "/docs",
    }


# 路由
app.include_router(auth.router, prefix="/api/v1/auth", tags=["鉴权"])
app.include_router(dashboard.router, prefix="/api/v1/dashboard", tags=["公开面板"])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["管理后台"])
app.include_router(materials.router, prefix="/api/v1/materials", tags=["资料看板库"])

# WorkBuddy MCP 连接器（/mcp，需 MCP_TOKEN）
app.mount("/", mcp_app)  # 根挂载：显式路由优先，剩余路径进入 MCP
