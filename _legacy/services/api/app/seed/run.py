"""seed 入口：幂等 upsert（按自然键更新，已存在则更新，不存在才插入）。

- 设计目标：数据写在 app/seed/data.py，但「改了数据再跑 seed」应当更新库而不是被跳过。
- 自然键：分组=num；系统条目=(group_id, name)；任务=title；KPI=按 code 更新最新一条快照。
- 支持 `python -m app.seed.run --reset` 先清空可种子表再重灌（保留问卷与审计数据）。

注意：保持 `seed()` 无参，供 dev_local.py 调用；`__main__` 兼容 docker 的
`python -m app.seed.run`（无参）调用。
"""
import argparse
import asyncio
import os
from pathlib import Path
from typing import List, Optional

# 本地直接运行（python -m app.seed.run）时默认用 SQLite；
# 若环境已设 DATABASE_URL（docker/生产走 Postgres）则尊重之。
_DB_PATH = Path(__file__).resolve().parent.parent.parent / "kege_portal.db"
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_DB_PATH}")

from loguru import logger
from sqlalchemy import delete, desc, select

from app.database import AsyncSessionLocal
from app.models import KpiSnapshot, SystemGroup, SystemItem, Task
from app.seed.data import KPIS, SYSTEM_GROUPS, TASKS


# --------------------------------------------------------------------------
# upsert 核心（被 data.py 种子与 manage_seed.py 的 CSV 导入共用）
# --------------------------------------------------------------------------
async def upsert_groups(session, groups: List[dict]) -> None:
    for g in groups:
        existing = (
            await session.execute(select(SystemGroup).where(SystemGroup.num == g["num"]))
        ).scalars().first()
        if existing:
            existing.title = g["title"]
            existing.subtitle = g.get("subtitle")
            existing.sort_order = g.get("sort_order", existing.sort_order)
            logger.debug(f"update group {g['num']}")
        else:
            session.add(
                SystemGroup(
                    num=g["num"],
                    title=g["title"],
                    subtitle=g.get("subtitle"),
                    sort_order=g.get("sort_order", 0),
                )
            )
            logger.debug(f"insert group {g['num']}")


async def upsert_items(session, items: List[dict]) -> None:
    groups = (await session.execute(select(SystemGroup))).scalars().all()
    num2id = {g.num: g.id for g in groups}
    for it in items:
        gid = num2id.get(it["group_num"])
        if gid is None:
            logger.warning(f"skip item '{it.get('name')}': 找不到分组 {it.get('group_num')}")
            continue
        existing = (
            await session.execute(
                select(SystemItem).where(
                    SystemItem.group_id == gid, SystemItem.name == it["name"]
                )
            )
        ).scalars().first()
        if existing:
            existing.icon = it.get("icon", existing.icon)
            existing.url = it.get("url", existing.url)
            existing.description = it.get("description", existing.description)
            existing.is_active = it.get("is_active", existing.is_active)
            existing.sort_order = it.get("sort_order", existing.sort_order)
            logger.debug(f"update item {it['name']}")
        else:
            session.add(
                SystemItem(
                    group_id=gid,
                    name=it["name"],
                    icon=it.get("icon", "fas fa-robot"),
                    url=it.get("url"),
                    description=it.get("description"),
                    is_active=it.get("is_active", True),
                    sort_order=it.get("sort_order", 0),
                )
            )
            logger.debug(f"insert item {it['name']}")


async def upsert_tasks(session, tasks: List[dict]) -> None:
    for t in tasks:
        existing = (
            await session.execute(select(Task).where(Task.title == t["title"]))
        ).scalars().first()
        if existing:
            existing.owner = t.get("owner", existing.owner)
            existing.track = t.get("track", existing.track)
            existing.status = t.get("status", existing.status)
            existing.deadline = t.get("deadline", existing.deadline)
            existing.sort_order = t.get("sort_order", existing.sort_order)
            # 不动 version（乐观锁由管理后台使用）
            logger.debug(f"update task {t['title']}")
        else:
            session.add(
                Task(
                    title=t["title"],
                    owner=t.get("owner"),
                    track=t.get("track", "domestic"),
                    status=t.get("status", "pending"),
                    deadline=t.get("deadline"),
                    sort_order=t.get("sort_order", 0),
                )
            )
            logger.debug(f"insert task {t['title']}")


async def upsert_kpis(session, kpis: List[dict]) -> None:
    for k in kpis:
        latest = (
            await session.execute(
                select(KpiSnapshot)
                .where(KpiSnapshot.code == k["code"])
                .order_by(desc(KpiSnapshot.captured_at))
            )
        ).scalars().first()
        if latest:
            latest.label = k.get("label", latest.label)
            latest.value = k.get("value", latest.value)
            latest.unit = k.get("unit", latest.unit)
            latest.note = k.get("note", latest.note)
            logger.debug(f"update kpi {k['code']}")
        else:
            session.add(
                KpiSnapshot(
                    code=k["code"],
                    label=k["label"],
                    value=k.get("value", 0),
                    unit=k.get("unit"),
                    note=k.get("note"),
                )
            )
            logger.debug(f"insert kpi {k['code']}")


# --------------------------------------------------------------------------
# 从 data.py 常量构造 upsert 入参
# --------------------------------------------------------------------------
def _groups_from_data() -> List[dict]:
    out = []
    for order, grp in enumerate(SYSTEM_GROUPS, start=1):
        out.append(
            {
                "num": grp["num"],
                "title": grp["title"],
                "subtitle": grp.get("subtitle"),
                "sort_order": grp.get("sort_order", order * 10),
            }
        )
    return out


def _items_from_data() -> List[dict]:
    out = []
    for grp in SYSTEM_GROUPS:
        for idx, (name, icon, url) in enumerate(grp["items"], start=1):
            out.append(
                {
                    "group_num": grp["num"],
                    "name": name,
                    "icon": icon,
                    "url": url,
                    "is_active": True,
                    "sort_order": idx * 10,
                }
            )
    return out


def _tasks_from_data() -> List[dict]:
    out = []
    for idx, (title, owner, track, status, deadline) in enumerate(TASKS, start=1):
        out.append(
            {
                "title": title,
                "owner": owner,
                "track": track,
                "status": status,
                "deadline": deadline,
                "sort_order": idx * 10,
            }
        )
    return out


def _kpis_from_data() -> List[dict]:
    out = []
    for code, label, value, unit in KPIS:
        out.append(
            {"code": code, "label": label, "value": value, "unit": unit, "note": "initial seed"}
        )
    return out


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------
async def seed() -> None:
    async with AsyncSessionLocal() as session:
        await upsert_groups(session, _groups_from_data())
        # 显式 flush：确保分组已落库并有主键，避免 items 关联分组时读到空列表（Postgres 首启竞态）
        await session.flush()
        await upsert_items(session, _items_from_data())
        await upsert_tasks(session, _tasks_from_data())
        await upsert_kpis(session, _kpis_from_data())
        await session.commit()
    logger.success("seed(upsert) 完成：6 组 / 66 系统 / 22 任务 / 4 KPI")


async def reset() -> None:
    """清空可种子表（保留 survey_submission 与 audit_log）。"""
    async with AsyncSessionLocal() as session:
        # 先删有外键依赖的子表
        await session.execute(delete(SystemItem))
        await session.execute(delete(SystemGroup))
        await session.execute(delete(Task))
        await session.execute(delete(KpiSnapshot))
        await session.commit()
    logger.success("reset 完成：已清空 sys_item/sys_group/task/kpi_snapshot（问卷与审计保留）")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="kege-portal 种子数据（幂等 upsert）")
    ap.add_argument("--reset", action="store_true", help="先清空可种子表再重灌")
    args = ap.parse_args()
    if args.reset:
        asyncio.run(reset())
    asyncio.run(seed())
