"""SQLAlchemy ORM 模型 - 系统/分组"""
from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class SystemGroup(Base):
    """系统分组（6 大行业）"""
    __tablename__ = "sys_group"
    __table_args__ = (
        UniqueConstraint("num", name="uq_sys_group_num"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    num: Mapped[str] = mapped_column(String(8), nullable=False, comment='编号，如 "01"')
    title: Mapped[str] = mapped_column(String(64), nullable=False, comment="中文标题")
    subtitle: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, comment="英文副标题")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    items: Mapped[List["SystemItem"]] = relationship(
        back_populates="group",
        cascade="all, delete-orphan",
        order_by="SystemItem.sort_order",
    )


class SystemItem(Base):
    """系统条目（66 款 AI 智能体）"""
    __tablename__ = "sys_item"
    __table_args__ = (
        UniqueConstraint("group_id", "name", name="uq_sys_item_group_name"),
        Index("idx_sys_item_group_active", "group_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("sys_group.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="中文名称")
    icon: Mapped[str] = mapped_column(
        String(64), default="fas fa-robot", nullable=False, comment="FontAwesome 图标 class"
    )
    url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True, comment="直达地址")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    group: Mapped["SystemGroup"] = relationship(back_populates="items")
