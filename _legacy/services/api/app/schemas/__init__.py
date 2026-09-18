"""Pydantic 响应模型"""
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.task import (
    STATUS_PENDING,
    STATUS_PROGRESS,
    STATUS_DONE,
    STATUS_RISK,
    TRACK_DOMESTIC,
    TRACK_OVERSEAS,
)


# ============== System ==============
class SystemItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    icon: str
    url: Optional[str] = None
    description: Optional[str] = None
    is_active: bool = True
    sort_order: int = 0


class SystemGroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    num: str
    title: str
    subtitle: Optional[str] = None
    sort_order: int = 0
    items: List[SystemItemOut] = []


class SystemsPayload(BaseModel):
    groups: List[SystemGroupOut]
    total: int = Field(description="系统总数")
    active: int = Field(description="上架中数量")


# ============== Task ==============
class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    owner: Optional[str] = None
    track: str
    status: str
    deadline: Optional[str] = None
    sort_order: int = 0
    version: int = 1


class TaskUpdateIn(BaseModel):
    title: Optional[str] = None
    owner: Optional[str] = None
    track: Optional[str] = Field(default=None, pattern=f"^({TRACK_DOMESTIC}|{TRACK_OVERSEAS})$")
    status: Optional[str] = Field(
        default=None,
        pattern=f"^({STATUS_PENDING}|{STATUS_PROGRESS}|{STATUS_DONE}|{STATUS_RISK})$",
    )
    deadline: Optional[str] = None
    sort_order: Optional[int] = None
    version: int = Field(..., description="乐观锁版本，前端更新时必须传当前版本")


# ============== KPI ==============
class KpiOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    label: str
    value: int
    unit: Optional[str] = None
    captured_at: datetime


class KpisPayload(BaseModel):
    current: List[KpiOut] = Field(description="4 个 KPI 最新值")


# ============== Bundle ==============
class HeroStats(BaseModel):
    systems_total: int
    industries_total: int
    new_this_month: int = Field(description="本月新增系统数（最近 30 天内创建）")


class DashboardBundle(BaseModel):
    """公开端点一次拿全部前端需要的快照"""
    stats: HeroStats
    systems: SystemsPayload
    kpis: KpisPayload
    tasks: List[TaskOut]


# ============== Survey ==============
class SurveyIn(BaseModel):
    dept: Optional[str] = Field(default=None, max_length=64)
    name: Optional[str] = Field(default=None, max_length=64)
    phone: Optional[str] = Field(default=None, max_length=32)
    submit_date: Optional[date] = None
    a1: Optional[str] = None
    a2: Optional[str] = None
    a3: Optional[str] = None
    a4: Optional[str] = None
    b1: Optional[str] = None
    b2: Optional[str] = None
    b3: Optional[str] = None
    b4: Optional[str] = None
    b5: Optional[str] = None
    b6: Optional[str] = None
    c1: Optional[str] = None
    c2: Optional[str] = None
    c3: Optional[str] = None
    c4: Optional[str] = None
    d1: Optional[str] = None
    d2: Optional[str] = None
    d3: Optional[str] = None
    d4: Optional[str] = None
    e1: Optional[str] = None
    e2: Optional[str] = None
    e3: Optional[str] = None
    f1: Optional[str] = None
    f2: Optional[str] = None
    f3: Optional[str] = None
    f4: Optional[str] = None


class SurveyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dept: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    submit_date: Optional[date] = None
    submitted_at: datetime
