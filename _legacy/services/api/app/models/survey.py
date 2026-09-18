"""SQLAlchemy ORM 模型 - 战略调研问卷"""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Date, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


# 24 个业务字段（A1..F4），平铺为 TEXT 列
ANSWER_FIELDS = [
    "a1", "a2", "a3", "a4",
    "b1", "b2", "b3", "b4", "b5", "b6",
    "c1", "c2", "c3", "c4",
    "d1", "d2", "d3", "d4",
    "e1", "e2", "e3",
    "f1", "f2", "f3", "f4",
]


class SurveySubmission(Base):
    """问卷提交记录"""
    __tablename__ = "survey_submission"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dept: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    submit_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    submitter_ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)

    # 24 个业务字段
    a1: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    a2: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    a3: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    a4: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    b1: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    b2: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    b3: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    b4: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    b5: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    b6: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    c1: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    c2: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    c3: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    c4: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    d1: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    d2: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    d3: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    d4: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    e1: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    e2: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    e3: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    f1: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    f2: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    f3: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    f4: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
