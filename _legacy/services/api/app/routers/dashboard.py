"""公开读接口：总看板前端直接调用，无需鉴权"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from loguru import logger
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import ok
from app.database import get_db
from app.models import KpiSnapshot, SystemGroup, SystemItem, Task
from app.schemas import (
    DashboardBundle,
    HeroStats,
    KpiOut,
    KpisPayload,
    SystemsPayload,
)

router = APIRouter()


@router.get("/bundle", response_model=None, summary="一次拿全部前端需要的快照")
async def get_bundle(db: AsyncSession = Depends(get_db)):
    """公开端点：总看板 HTML 加载时调一次"""
    # 系统
    groups_q = (
        select(SystemGroup)
        .options(selectinload(SystemGroup.items))
        .order_by(SystemGroup.sort_order)
    )
    groups = (await db.execute(groups_q)).scalars().all()

    total_systems = sum(len(g.items) for g in groups)
    active_systems = sum(1 for g in groups for it in g.items if it.is_active)
    industries = len(groups)

    # 本月新增（最近 30 天内创建的 is_active 系统）
    threshold = datetime.now(timezone.utc) - timedelta(days=30)
    new_q = select(func.count(SystemItem.id)).where(
        SystemItem.is_active.is_(True), SystemItem.created_at >= threshold
    )
    new_this_month = (await db.execute(new_q)).scalar_one() or 0

    systems_payload = SystemsPayload(
        groups=groups,
        total=total_systems,
        active=active_systems,
    )

    # KPI（每 code 取最新一条）
    kpis = await _latest_kpis(db)

    # 任务
    tasks_q = select(Task).order_by(Task.track, Task.sort_order)
    tasks = (await db.execute(tasks_q)).scalars().all()

    bundle = DashboardBundle(
        stats=HeroStats(
            systems_total=total_systems,
            industries_total=industries,
            new_this_month=new_this_month,
        ),
        systems=systems_payload,
        kpis=KpisPayload(current=kpis),
        tasks=tasks,
    )
    return ok(bundle.model_dump(mode="json"))


@router.get("/systems", response_model=None, summary="系统列表（带分组）")
async def list_systems(db: AsyncSession = Depends(get_db)):
    groups_q = (
        select(SystemGroup)
        .options(selectinload(SystemGroup.items))
        .order_by(SystemGroup.sort_order)
    )
    groups = (await db.execute(groups_q)).scalars().all()
    total = sum(len(g.items) for g in groups)
    active = sum(1 for g in groups for it in g.items if it.is_active)
    return ok(
        SystemsPayload(groups=groups, total=total, active=active).model_dump(mode="json")
    )


@router.get("/tasks", response_model=None, summary="任务列表")
async def list_tasks(
    track: Optional[str] = Query(default=None, pattern="^(domestic|overseas)$"),
    status: Optional[str] = Query(
        default=None, pattern="^(pending|progress|done|risk)$"
    ),
    db: AsyncSession = Depends(get_db),
):
    q = select(Task)
    if track:
        q = q.where(Task.track == track)
    if status:
        q = q.where(Task.status == status)
    q = q.order_by(Task.track, Task.sort_order)
    rows = (await db.execute(q)).scalars().all()
    return ok([{
        "id": t.id,
        "title": t.title,
        "owner": t.owner,
        "track": t.track,
        "status": t.status,
        "deadline": t.deadline,
        "sort_order": t.sort_order,
        "version": t.version,
    } for t in rows])


@router.get("/kpis", response_model=None, summary="4 个 KPI 当前值")
async def list_kpis(db: AsyncSession = Depends(get_db)):
    rows = await _latest_kpis(db)
    return ok(KpisPayload(current=rows).model_dump(mode="json"))


async def _latest_kpis(db: AsyncSession) -> list[KpiOut]:
    """每个 code 取 captured_at 最大的那条"""
    subq = (
        select(KpiSnapshot.code, func.max(KpiSnapshot.captured_at).label("mx"))
        .group_by(KpiSnapshot.code)
        .subquery()
    )
    q = (
        select(KpiSnapshot)
        .join(subq, (KpiSnapshot.code == subq.c.code) & (KpiSnapshot.captured_at == subq.c.mx))
        .order_by(KpiSnapshot.code)
    )
    rows = (await db.execute(q)).scalars().all()
    return [KpiOut.model_validate(r) for r in rows]
