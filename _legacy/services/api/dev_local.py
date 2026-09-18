"""
本地开发启动脚本（无需 Docker / Postgres）

用法：
    python dev_local.py

环境变量（可选）：
    ADMIN_PASSWORD  - 管理员密码，默认 admin123
    JWT_SECRET      - JWT 签名密钥
    DB_PATH         - SQLite 文件路径，默认 ./kege_portal.db
"""
import asyncio
import os
import sys
from pathlib import Path

# 强制使用 SQLite
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{Path(__file__).parent / 'kege_portal.db'}")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")  # 暂未用

# 必须在 import app.* 之前
sys.path.insert(0, str(Path(__file__).parent))

from loguru import logger
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.config import settings
from app.database import Base, engine
import app.models  # noqa: F401  确保所有模型都注册到 Base
from app.seed.run import seed


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_conn, _):
    """SQLite 外键约束"""
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


async def init_db():
    """直接用 create_all 跳过 Alembic（开发环境足够）"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.success(f"DB 已就绪: {settings.database_url}")


async def main():
    logger.info("=" * 50)
    logger.info("kege-portal 本地开发模式（SQLite）")
    logger.info("=" * 50)
    await init_db()
    await seed()
    logger.success("启动 uvicorn…")

    import uvicorn
    config = uvicorn.Config(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8001")),
        log_level="info",
    )
    server = uvicorn.Server(config)
    await server.serve()


if __name__ == "__main__":
    asyncio.run(main())
