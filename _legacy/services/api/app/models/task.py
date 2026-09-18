"""SQLAlchemy ORM 模型 - 任务看板"""
from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

TRACK_DOMESTIC = "domestic"
TRACK_OVERSEAS = "overseas"
TRACK_VALUES = (TRACK_DOMESTIC, TRACK_OVERSEAS)

STATUS_PENDING = "pending"
STATUS_PROGRESS = "progress"
STATUS_DONE = "done"
STATUS_RISK = "risk"
STATUS_VALUES = (STATUS_PENDING, STATUS_PROGRESS, STATUS_DONE, STATUS_RISK)


class Task(Base):
    """双轨项目任务"""
    __tablename__ = "task"
    __table_args__ = (
        CheckConstraint(
            f"track IN {TRACK_VALUES!r}", name="ck_task_track"
        ),
        CheckConstraint(
            f"status IN {STATUS_VALUES!r}", name="ck_task_status"
        ),
        Index("idx_task_track_status", "track", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    owner: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    track: Mapped[str] = mapped_column(String(16), nullable=False, default=TRACK_DOMESTIC)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=STATUS_PENDING)
    deadline: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, comment='如 "2028-Q1"')
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="乐观锁版本")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
