"""种子数据管理：在 CSV 中维护数据，再同步进数据库。

适用场景（方案 B「治标」）：
  非开发者不想改 Python，就可以在 Excel 里编辑下面 4 个 CSV，然后跑 import 同步入库。
  - seed_groups.csv : num,title,subtitle,sort_order
  - seed_items.csv  : group_num,name,icon,url,description,is_active,sort_order
  - seed_tasks.csv  : title,owner,track,status,deadline,sort_order
  - seed_kpis.csv   : code,label,value,unit,note

用法（在 services/api 目录执行）：
  python -m app.seed.manage_seed export     # 当前库 -> CSV
  python -m app.seed.manage_seed import      # CSV  -> 库（按自然键 upsert）
  python -m app.seed.manage_seed reset       # 清空可种子表

说明：
  - CSV 用 utf-8-sig（带 BOM），Excel 打开中文不乱码。
  - import 是 upsert：库里已有则更新，没有才插入，可反复执行。
  - 本地默认打本目录的 kege_portal.db（与 dev_local.py 一致）；若环境已设
    DATABASE_URL 则尊重环境变量（docker/生产走 Postgres）。
"""
import argparse
import csv
import os
from pathlib import Path

# 必须在 import app.* 之前设置数据库 URL（与 dev_local.py 同款逻辑）
_DB_PATH = Path(__file__).resolve().parent.parent.parent / "kege_portal.db"
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_DB_PATH}")

import asyncio  # noqa: E402

from app.database import AsyncSessionLocal  # noqa: E402
from app.models import KpiSnapshot, SystemGroup, SystemItem, Task  # noqa: E402
from app.seed import run as seed_run  # noqa: E402
from loguru import logger  # noqa: E402
from sqlalchemy import desc, select  # noqa: E402

CSV_DIR = Path(__file__).resolve().parent / "seed_data"
CSV_DIR.mkdir(exist_ok=True)


def _to_bool(v) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "y", "是")


# --------------------------------------------------------------------------
# export：库 -> CSV
# --------------------------------------------------------------------------
async def export_csv() -> None:
    async with AsyncSessionLocal() as s:
        groups = (await s.execute(select(SystemGroup).order_by(SystemGroup.sort_order))).scalars().all()
        items = (await s.execute(select(SystemItem).order_by(SystemItem.sort_order))).scalars().all()
        tasks = (await s.execute(select(Task).order_by(Task.sort_order))).scalars().all()
        kpis = (await s.execute(select(KpiSnapshot).order_by(KpiSnapshot.code))).scalars().all()
        id2num = {g.id: g.num for g in groups}

        with open(CSV_DIR / "seed_groups.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["num", "title", "subtitle", "sort_order"])
            for g in groups:
                w.writerow([g.num, g.title, g.subtitle or "", g.sort_order])

        with open(CSV_DIR / "seed_items.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["group_num", "name", "icon", "url", "description", "is_active", "sort_order"])
            for it in items:
                w.writerow([
                    id2num.get(it.group_id, ""),
                    it.name, it.icon, it.url or "",
                    it.description or "", it.is_active, it.sort_order,
                ])

        with open(CSV_DIR / "seed_tasks.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["title", "owner", "track", "status", "deadline", "sort_order"])
            for t in tasks:
                w.writerow([t.title, t.owner or "", t.track, t.status, t.deadline or "", t.sort_order])

        with open(CSV_DIR / "seed_kpis.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["code", "label", "value", "unit", "note"])
            for k in kpis:
                w.writerow([k.code, k.label, k.value, k.unit or "", k.note or ""])

    logger.success(f"已导出 CSV：{CSV_DIR}（groups={len(groups)} items={len(items)} tasks={len(tasks)} kpis={len(kpis)}）")


# --------------------------------------------------------------------------
# import：CSV -> 库（upsert）
# --------------------------------------------------------------------------
async def import_csv() -> None:
    groups, items, tasks, kpis = [], [], [], []

    p = CSV_DIR / "seed_groups.csv"
    if p.exists():
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                groups.append({
                    "num": r["num"].strip(),
                    "title": r["title"].strip(),
                    "subtitle": (r.get("subtitle") or None),
                    "sort_order": int(r.get("sort_order") or 0),
                })

    p = CSV_DIR / "seed_items.csv"
    if p.exists():
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                items.append({
                    "group_num": r["group_num"].strip(),
                    "name": r["name"].strip(),
                    "icon": (r.get("icon") or "fas fa-robot"),
                    "url": (r.get("url") or None),
                    "description": (r.get("description") or None),
                    "is_active": _to_bool(r.get("is_active", "true")),
                    "sort_order": int(r.get("sort_order") or 0),
                })

    p = CSV_DIR / "seed_tasks.csv"
    if p.exists():
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                tasks.append({
                    "title": r["title"].strip(),
                    "owner": (r.get("owner") or None),
                    "track": (r.get("track") or "domestic"),
                    "status": (r.get("status") or "pending"),
                    "deadline": (r.get("deadline") or None),
                    "sort_order": int(r.get("sort_order") or 0),
                })

    p = CSV_DIR / "seed_kpis.csv"
    if p.exists():
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                kpis.append({
                    "code": r["code"].strip(),
                    "label": r["label"].strip(),
                    "value": int(r.get("value") or 0),
                    "unit": (r.get("unit") or None),
                    "note": (r.get("note") or None),
                })

    async with AsyncSessionLocal() as s:
        await seed_run.upsert_groups(s, groups)
        await seed_run.upsert_items(s, items)
        await seed_run.upsert_tasks(s, tasks)
        await seed_run.upsert_kpis(s, kpis)
        await s.commit()
    logger.success(
        f"已从 CSV upsert 入库：groups={len(groups)} items={len(items)} tasks={len(tasks)} kpis={len(kpis)}"
    )


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description="kege-portal 种子数据管理（CSV <-> DB）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("export", help="当前库 -> CSV")
    sub.add_parser("import", help="CSV -> 库（upsert）")
    sub.add_parser("reset", help="清空可种子表")
    args = ap.parse_args()

    if args.cmd == "export":
        asyncio.run(export_csv())
    elif args.cmd == "import":
        asyncio.run(import_csv())
    elif args.cmd == "reset":
        asyncio.run(seed_run.reset())


if __name__ == "__main__":
    main()
