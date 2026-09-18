"""SQLAlchemy ORM 模型 - KPI 仪表盘"""
from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, DateTime, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class KpiSnapshot(Base):
    """KPI 数值快照（保留历史，可回放趋势）"""
    __tablename__ = "kpi_snapshot"
    __table_args__ = (
        Index("idx_kpi_code_time", "code", "captured_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, comment='如 "compute"')
    label: Mapped[str] = mapped_column(String(64), nullable=False, comment='中文标签，如 "算力调用"')
    value: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    unit: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, comment='"次"/"元"/"个"')
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
