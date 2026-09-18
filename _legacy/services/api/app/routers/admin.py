"""管理后台写接口：任务/系统/KPI 增删改 + 问卷提交"""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BizCode, BizException, ok
from app.database import get_db
from app.models import AuditLog, KpiSnapshot, SurveySubmission, SystemGroup, SystemItem, Task
from app.schemas import SurveyIn
from app.security import get_current_admin

router = APIRouter()


# ============== Tasks ==============
@router.get("/tasks", response_model=None, summary="管理端：任务列表")
async def admin_list_tasks(db: AsyncSession = Depends(get_db), _: dict = Depends(get_current_admin)):
    rows = (await db.execute(select(Task).order_by(Task.track, Task.sort_order))).scalars().all()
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


class TaskPatch(BaseModel):
    title: Optional[str] = None
    owner: Optional[str] = None
    track: Optional[str] = None
    status: Optional[str] = None
    deadline: Optional[str] = None
    sort_order: Optional[int] = None
    version: int


@router.patch("/tasks/{task_id}", response_model=None, summary="管理端：更新任务（乐观锁）")
async def admin_update_task(
    task_id: int,
    body: TaskPatch,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    t = (await db.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
    if not t:
        raise BizException(BizCode.NOT_FOUND, "任务不存在", http_status=404)
    if t.version != body.version:
        raise BizException(
            BizCode.CONFLICT,
            f"版本冲突，当前版本 {t.version}",
            http_status=409,
        )

    before = {
        "title": t.title, "owner": t.owner, "track": t.track,
        "status": t.status, "deadline": t.deadline, "sort_order": t.sort_order,
    }
    for field in ("title", "owner", "track", "status", "deadline", "sort_order"):
        v = getattr(body, field)
        if v is not None:
            setattr(t, field, v)
    t.version += 1

    after = {
        "title": t.title, "owner": t.owner, "track": t.track,
        "status": t.status, "deadline": t.deadline, "sort_order": t.sort_order,
    }
    await _audit(db, request, "UPDATE", "task", str(t.id), before, after)
    await db.commit()
    return ok({"id": t.id, "version": t.version, **after})


# ============== KPIs ==============
class KpiPut(BaseModel):
    code: str
    label: str
    value: int
    unit: Optional[str] = None
    note: Optional[str] = None


@router.put("/kpis", response_model=None, summary="管理端：批量更新 KPI（追加快照）")
async def admin_put_kpis(
    items: List[KpiPut],
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    created_ids = []
    for it in items:
        snap = KpiSnapshot(
            code=it.code,
            label=it.label,
            value=it.value,
            unit=it.unit,
            note=it.note,
        )
        db.add(snap)
        await db.flush()
        created_ids.append(snap.id)
        await _audit(
            db, request, "UPDATE", "kpi", it.code,
            before=None,
            after={"value": it.value, "label": it.label, "unit": it.unit},
        )
    await db.commit()
    return ok({"created": created_ids, "count": len(created_ids)})


@router.get("/kpis/history", response_model=None, summary="管理端：KPI 快照历史（趋势图用）")
async def admin_kpi_history(
    limit_per_code: int = 50,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    if limit_per_code < 1 or limit_per_code > 500:
        raise BizException(BizCode.PARAM_ERROR, "limit_per_code 参数错误")
    rows = (await db.execute(
        select(KpiSnapshot).order_by(KpiSnapshot.code, KpiSnapshot.captured_at)
    )).scalars().all()
    grouped: dict = {}
    for r in rows:
        g = grouped.setdefault(r.code, {"code": r.code, "label": r.label, "unit": r.unit, "points": []})
        g["points"].append({
            "value": r.value,
            "captured_at": r.captured_at.isoformat(),
            "note": r.note,
        })
    out = []
    for g in grouped.values():
        g["points"] = g["points"][-limit_per_code:]  # 每指标只留最近 N 个点
        out.append(g)
    out.sort(key=lambda x: x["code"])
    return ok(out)


# ============== Systems ==============
class SystemPatch(BaseModel):
    name: Optional[str] = None
    icon: Optional[str] = None
    url: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None


@router.patch("/systems/{item_id}", response_model=None, summary="管理端：更新系统条目")
async def admin_update_system(
    item_id: int,
    body: SystemPatch,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    it = (await db.execute(select(SystemItem).where(SystemItem.id == item_id))).scalar_one_or_none()
    if not it:
        raise BizException(BizCode.NOT_FOUND, "系统不存在", http_status=404)
    before = {
        "name": it.name, "url": it.url, "icon": it.icon,
        "is_active": it.is_active, "sort_order": it.sort_order,
    }
    for f in ("name", "icon", "url", "description", "is_active", "sort_order"):
        v = getattr(body, f)
        if v is not None:
            setattr(it, f, v)
    after = {
        "name": it.name, "url": it.url, "icon": it.icon,
        "is_active": it.is_active, "sort_order": it.sort_order,
    }
    await _audit(db, request, "UPDATE", "system", str(it.id), before, after)
    await db.commit()
    return ok({"id": it.id, **after})


class SystemCreate(SystemPatch):
    group_id: int
    name: str


@router.post("/systems", response_model=None, summary="管理端：新增系统条目")
async def admin_create_system(
    body: SystemCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    grp = (await db.execute(
        select(SystemGroup).where(SystemGroup.id == body.group_id)
    )).scalar_one_or_none()
    if not grp:
        raise BizException(BizCode.NOT_FOUND, "分组不存在", http_status=404)
    it = SystemItem(
        group_id=body.group_id,
        name=body.name,
        icon=body.icon or "fas fa-rocket",
        url=body.url or "",
        description=body.description or "",
        is_active=body.is_active if body.is_active is not None else True,
        sort_order=body.sort_order if body.sort_order is not None else 999,
    )
    db.add(it)
    await db.flush()
    await _audit(db, request, "CREATE", "system", str(it.id), None,
                 {"group": grp.title, "name": it.name, "url": it.url})
    await db.commit()
    await db.refresh(it)
    return ok({"id": it.id, "group_id": it.group_id, "name": it.name,
               "icon": it.icon, "url": it.url, "description": it.description,
               "is_active": it.is_active, "sort_order": it.sort_order})


@router.delete("/systems/{item_id}", response_model=None, summary="管理端：删除系统条目")
async def admin_delete_system(
    item_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    it = (await db.execute(select(SystemItem).where(SystemItem.id == item_id))).scalar_one_or_none()
    if not it:
        raise BizException(BizCode.NOT_FOUND, "系统不存在", http_status=404)
    before = {"name": it.name, "url": it.url, "group_id": it.group_id}
    await db.delete(it)
    await _audit(db, request, "DELETE", "system", str(item_id), before, None)
    await db.commit()
    return ok({"deleted": item_id})


class GroupPatch(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    sort_order: Optional[int] = None


@router.patch("/groups/{group_id}", response_model=None, summary="管理端：更新分组标题/排序")
async def admin_update_group(
    group_id: int,
    body: GroupPatch,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    grp = (await db.execute(select(SystemGroup).where(SystemGroup.id == group_id))).scalar_one_or_none()
    if not grp:
        raise BizException(BizCode.NOT_FOUND, "分组不存在", http_status=404)
    before = {"num": grp.num, "title": grp.title, "subtitle": grp.subtitle, "sort_order": grp.sort_order}
    for f in ("title", "subtitle", "sort_order"):
        v = getattr(body, f)
        if v is not None:
            setattr(grp, f, v)
    after = {"num": grp.num, "title": grp.title, "subtitle": grp.subtitle, "sort_order": grp.sort_order}
    await _audit(db, request, "UPDATE", "group", str(grp.id), before, after)
    await db.commit()
    return ok({"id": grp.id, **after})


# ============== Surveys ==============
@router.post("/surveys", response_model=None, summary="公开：提交战略调研问卷")
async def submit_survey(
    body: SurveyIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """公开端点，匿名提交"""
    client_ip = request.client.host if request.client else None
    sub = SurveySubmission(submitter_ip=client_ip, **body.model_dump(exclude_none=True))
    db.add(sub)
    await db.commit()
    await db.refresh(sub)
    return ok({"id": sub.id, "submitted_at": sub.submitted_at.isoformat()})


@router.get("/surveys", response_model=None, summary="管理端：问卷列表（含答案明细）")
async def admin_list_surveys(
    page: int = 1,
    page_size: int = 20,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    if page < 1 or page_size < 1 or page_size > 200:
        raise BizException(BizCode.PARAM_ERROR, "分页参数错误")
    offset = (page - 1) * page_size
    total = (await db.execute(select(func.count()).select_from(SurveySubmission))).scalar_one()
    q = select(SurveySubmission).order_by(desc(SurveySubmission.submitted_at)).offset(offset).limit(page_size)
    rows = (await db.execute(q)).scalars().all()
    answer_fields = list(SurveyIn.model_fields.keys())
    return ok({
        "page": page,
        "page_size": page_size,
        "total": total,
        "items": [{
            "id": r.id,
            "dept": r.dept, "name": r.name, "phone": r.phone,
            "submit_date": r.submit_date.isoformat() if r.submit_date else None,
            "submitted_at": r.submitted_at.isoformat(),
            "answers": {f: getattr(r, f, None) for f in answer_fields},
        } for r in rows],
    })


# ============== Audit ==============
@router.get("/audit-logs", response_model=None, summary="管理端：审计日志（最近 200 条）")
async def admin_audit_logs(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    rows = (
        await db.execute(
            select(AuditLog).order_by(desc(AuditLog.created_at)).limit(200)
        )
    ).scalars().all()
    return ok([{
        "id": r.id, "actor": r.actor, "action": r.action,
        "resource": r.resource, "resource_id": r.resource_id,
        "before": r.before, "after": r.after,
        "ip": r.ip, "ua": r.ua, "created_at": r.created_at.isoformat(),
    } for r in rows])


# ============== helpers ==============
async def _audit(
    db: AsyncSession,
    request: Request,
    action: str,
    resource: str,
    resource_id: str,
    before: Optional[dict],
    after: Optional[dict],
) -> None:
    log = AuditLog(
        actor="admin",
        action=action,
        resource=resource,
        resource_id=resource_id,
        before=before,
        after=after,
        ip=request.client.host if request.client else None,
        ua=request.headers.get("user-agent", "")[:256],
    )
    db.add(log)
