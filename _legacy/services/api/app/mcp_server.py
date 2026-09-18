"""WorkBuddy MCP 连接器：把看板后端能力暴露给团队成员的 AI 任务

挂载方式（app/main.py）：app.mount("/", mcp_app)  下挂 /mcp 路径
鉴权：请求需带 token（Authorization: Bearer <MCP_TOKEN> 或 ?token=<MCP_TOKEN>），
     token 在 .env 的 MCP_TOKEN 配置，团队内分发。
"""
import json
from datetime import datetime, timezone

from sqlalchemy import select

from app.core import ok  # noqa: F401 (保留一致性)
from app.database import AsyncSessionLocal
from app.models import KpiSnapshot, MaterialBoard, MaterialFile, SystemItem, Task
from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "kege-kanban",
    instructions="凯格资料看板后端。可查询资料库/任务/KPI，更新任务状态与 KPI 数值。",
    streamable_http_path="/mcp",  # 以根挂载方式接入 FastAPI，端点即 /mcp
)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------- 工具：查询类 ----------
@mcp.tool()
async def list_materials() -> str:
    """列出服务器资料库的全部文件（名称/分类/大小/下载地址）"""
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(MaterialFile).order_by(MaterialFile.created_at.desc())
        )).scalars().all()
    items = [{
        "name": m.name, "category": m.category, "size_kb": round(m.size / 1024, 1),
        "url": f"/api/v1/materials/{m.id}/file",
    } for m in rows]
    return json.dumps({"total": len(items), "materials": items}, ensure_ascii=False, indent=2)


@mcp.tool()
async def list_boards() -> str:
    """列出资料看板库的项目看板（名称/客户/包含的资料数）"""
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(MaterialBoard).order_by(MaterialBoard.created_at.desc())
        )).scalars().all()
    items = [{"name": b.name, "client": b.client, "material_count": len(b.material_ids or [])} for b in rows]
    return json.dumps({"boards": items}, ensure_ascii=False, indent=2)


@mcp.tool()
async def list_tasks(track: str = "") -> str:
    """列出双轨任务看板。track 可选：domestic=国内 / overseas=海外，留空返回全部"""
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(Task).order_by(Task.track, Task.sort_order))).scalars().all()
    items = [{
        "title": t.title, "owner": t.owner, "track": t.track,
        "status": t.status, "deadline": t.deadline, "version": t.version,
    } for t in rows if not track or t.track == track]
    return json.dumps({"total": len(items), "tasks": items}, ensure_ascii=False, indent=2)


@mcp.tool()
async def get_kpis() -> str:
    """获取 4 个 KPI 的当前值（应用接入/算力调用/模型推理/平台收入）"""
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(KpiSnapshot))).scalars().all()
    latest = {}
    for r in rows:
        if r.code not in latest or (r.captured_at and r.captured_at > latest[r.code].captured_at):
            latest[r.code] = r
    items = [{"code": k.code, "label": k.label, "value": k.value, "unit": k.unit} for k in latest.values()]
    return json.dumps({"kpis": items}, ensure_ascii=False, indent=2)


# ---------- 工具：写操作 ----------
@mcp.tool()
async def set_task_status(title: str, status: str) -> str:
    """按任务标题更新任务状态。status 取值：pending=待启动 / progress=进行中 / done=已完成 / risk=风险"""
    if status not in ("pending", "progress", "done", "risk"):
        return json.dumps({"error": "status 必须是 pending/progress/done/risk"}, ensure_ascii=False)
    async with AsyncSessionLocal() as db:
        t = (await db.execute(select(Task).where(Task.title == title))).scalars().first()
        if not t:
            return json.dumps({"error": f"找不到任务「{title}」"}, ensure_ascii=False)
        before = t.status
        t.status = status
        t.version += 1
        await db.commit()
    return json.dumps({"ok": True, "task": title, "status": f"{before} -> {status}"}, ensure_ascii=False)


@mcp.tool()
async def update_kpi(code: str, value: int, note: str = "") -> str:
    """更新 KPI 数值（追加快照，保留历史）。code 取值：app=应用接入 / compute=算力调用 / model=模型推理 / revenue=平台收入"""
    labels = {"app": "应用接入", "compute": "算力调用", "model": "模型推理", "revenue": "平台收入"}
    if code not in labels:
        return json.dumps({"error": "code 必须是 app/compute/model/revenue"}, ensure_ascii=False)
    async with AsyncSessionLocal() as db:
        db.add(KpiSnapshot(code=code, label=labels[code], value=value,
                           unit={"revenue": "元"}.get(code, "次" if code != "app" else "个"),
                           note=note or "MCP 更新"))
        await db.commit()
    return json.dumps({"ok": True, "kpi": labels[code], "new_value": value}, ensure_ascii=False)


@mcp.tool()
async def get_help() -> str:
    """获取看板使用说明（访问地址、如何上传资料、常见问题）"""
    return json.dumps({
        "访问地址": {
            "内网": "http://192.168.1.14",
            "外网": "公网隧道地址以群里最新通知为准（trycloudflare.com 结尾）",
            "管理后台": "http://192.168.1.14/admin/（需管理员密码）",
        },
        "上传资料": "浏览器打开看板 → 点「导入文件」或拖拽文件进页面 → 等 2 秒自动同步，所有人可见",
        "预览支持": "PDF/HTML/图片可直接在线预览；Office 文档点下载用本机软件打开",
        "注意": "必须从网址打开看板，不要双击本地 HTML 文件",
    }, ensure_ascii=False, indent=2)
