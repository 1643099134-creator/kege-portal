"""资料看板库接口：上传 / 列表 / 下载 / 删除 + 看板同步

设计要点：
- 文件本体存磁盘（app 同级 data/materials/），元数据入 SQLite；
- material 记录的 url 由前端拼接（/api/v1/materials/{id}/file）；
- 上传公开（与问卷一致，页面上传免登录）；删除与看板写操作需管理员 JWT。
"""
import asyncio
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from loguru import logger
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BizCode, BizException, ok
from app.database import get_db
from app.models import MaterialBoard, MaterialFile
from app.security import get_current_admin

router = APIRouter()

STORAGE_DIR = Path(__file__).resolve().parents[2] / "data" / "materials"

KIND_MAP = {
    "pdf": "pdf", "ppt": "ppt", "pptx": "ppt", "xls": "excel", "xlsx": "excel",
    "doc": "word", "docx": "word", "html": "html", "htm": "html",
    "png": "image", "jpg": "image", "jpeg": "image", "gif": "image",
    "webp": "image", "svg": "image", "mp4": "video", "webm": "video",
    "mp3": "audio", "wav": "audio", "txt": "text", "md": "text", "csv": "text",
}

MAX_SIZE = 20 * 1024 * 1024  # 与 nginx client_max_body_size 对齐

# 可转换为 PDF 在线预览的 Office 类型
CONVERTIBLE = {"doc", "docx", "xls", "xlsx", "ppt", "pptx"}
PREVIEW_SUFFIX = ".preview.pdf"


def _preview_pdf_path(stored_name: str) -> Path:
    return STORAGE_DIR / (stored_name + PREVIEW_SUFFIX)


async def _convert_to_preview_pdf(stored_name: str) -> None:
    """调用 LibreOffice 将 Office 文档转出 PDF 副本（同目录，后缀 .preview.pdf）"""
    src = STORAGE_DIR / stored_name
    try:
        def run():
            import subprocess
            subprocess.run(
                ["soffice", "--headless", "--convert-to", "pdf",
                 "--outdir", str(STORAGE_DIR), str(src)],
                check=True, capture_output=True, timeout=120,
            )
        await asyncio.to_thread(run)
        produced = src.with_suffix(".pdf")
        target = _preview_pdf_path(stored_name)
        if produced.exists():
            produced.replace(target)
            logger.info(f"预览 PDF 已生成: {target.name}")
    except Exception as e:  # 转换失败不影响原件
        logger.warning(f"Office 转 PDF 失败（不影响原件）: {stored_name} -> {e}")


# 正在补转中的文件（避免同一文件被并发重复转换）
_PENDING_CONVERSIONS: set[str] = set()


async def _ensure_preview_pdf(m: MaterialFile) -> None:
    """按需补转预览副本：副本缺失且原件为可转换类型时，后台重新转换一次。

    解决历史问题：上传时转换失败（文件损坏/服务繁忙）后，该文件将永久无法在线预览。
    """
    if m.ext not in CONVERTIBLE:
        return
    src = STORAGE_DIR / m.stored_name
    if not src.exists() or m.stored_name in _PENDING_CONVERSIONS:
        return
    _PENDING_CONVERSIONS.add(m.stored_name)
    try:
        logger.info(f"预览副本缺失，触发补转: {m.name}")
        await _convert_to_preview_pdf(m.stored_name)
    finally:
        _PENDING_CONVERSIONS.discard(m.stored_name)


def _detect(name: str) -> tuple[str, str]:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ext, KIND_MAP.get(ext, "other")


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", name)[:120] or "file"


def _material_out(m: MaterialFile) -> dict:
    out = {
        "id": m.id, "name": m.name, "ext": m.ext, "kind": m.kind,
        "size": m.size, "category": m.category,
        "addedAt": int(m.created_at.timestamp() * 1000) if m.created_at else None,
        "url": f"/api/v1/materials/{m.id}/file",
    }
    # Office 且已生成 PDF 副本 → 预览地址指向副本，kind 按 pdf 走在线渲染
    if m.ext in CONVERTIBLE and _preview_pdf_path(m.stored_name).exists():
        out["original_kind"] = m.kind
        out["original_url"] = out["url"]
        out["kind"] = "pdf"
        out["url"] = f"/api/v1/materials/{m.id}/file?preview_copy=1&preview=1"
    return out


def _board_out(b: MaterialBoard) -> dict:
    return {
        "id": b.id, "name": b.name, "client": b.client or "",
        "note": b.note or "", "createdAt": int(b.created_at.timestamp() * 1000) if b.created_at else None,
        "materialIds": b.material_ids or [],
    }


@router.get("/bundle", response_model=None, summary="资料库：元数据 + 看板（公开）")
async def materials_bundle(db: AsyncSession = Depends(get_db)):
    ms = (await db.execute(select(MaterialFile).order_by(MaterialFile.created_at.desc()))).scalars().all()
    bs = (await db.execute(select(MaterialBoard).order_by(MaterialBoard.created_at.desc()))).scalars().all()
    return ok({"materials": [_material_out(m) for m in ms], "boards": [_board_out(b) for b in bs]})


@router.post("/upload", response_model=None, summary="资料库：上传文件（公开）")
async def upload_material(
    request: Request,
    file: UploadFile = File(...),
    category: str = Form("其他"),
    db: AsyncSession = Depends(get_db),
):
    raw = await file.read()
    if len(raw) > MAX_SIZE:
        raise BizException(BizCode.PARAM_ERROR, "文件超过 20MB 限制", http_status=413)
    if not raw:
        raise BizException(BizCode.PARAM_ERROR, "空文件")

    name = file.filename or "unnamed"
    ext, kind = _detect(name)

    # 幂等：同名同大小的文件已存在 → 直接返回已有记录（防止客户端重复上传刷库）
    dup = (await db.execute(
        select(MaterialFile).where(
            MaterialFile.name == name, MaterialFile.size == len(raw)
        )
    )).scalars().first()
    if dup:
        return ok(_material_out(dup))
    mid = uuid.uuid4().hex[:20]
    stored = f"{mid}__{_safe_name(name)}"
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    (STORAGE_DIR / stored).write_bytes(raw)

    rec = MaterialFile(
        id=mid, name=name, ext=ext, kind=kind, size=len(raw),
        category=category or "其他", stored_name=stored,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)

    # Office 文档后台转换 PDF 副本（不阻塞响应、失败不影响上传）
    if rec.ext in CONVERTIBLE:
        asyncio.create_task(_convert_to_preview_pdf(rec.stored_name))

    return ok(_material_out(rec))


@router.get("/{material_id}/file", response_model=None, summary="资料库：下载/预览文件（公开）")
async def download_material(material_id: str, preview: str = "", preview_copy: str = "", db: AsyncSession = Depends(get_db)):
    m = (await db.execute(select(MaterialFile).where(MaterialFile.id == material_id))).scalar_one_or_none()
    if not m:
        raise BizException(BizCode.NOT_FOUND, "资料不存在", http_status=404)
    path = STORAGE_DIR / m.stored_name
    is_copy = False
    if preview_copy == "1":
        copy_path = _preview_pdf_path(m.stored_name)
        if copy_path.exists():
            path = copy_path
            is_copy = True
        else:
            # 副本缺失：可转换类型则后台补转一次（下次刷新即可预览）
            if m.ext in CONVERTIBLE and path.exists():
                asyncio.create_task(_ensure_preview_pdf(m))
                raise BizException(BizCode.NOT_FOUND, "预览副本正在生成中，请稍后刷新重试", http_status=404)
            raise BizException(
                BizCode.NOT_FOUND,
                "该文件类型不支持在线预览，请下载后查看" if not path.exists() else "预览副本尚未生成，请稍后刷新重试",
                http_status=404,
            )
    if not path.exists():
        raise BizException(BizCode.NOT_FOUND, "文件已丢失", http_status=404)
    from urllib.parse import quote
    if preview == "1":
        # 在线预览：inline，浏览器可直接渲染 PDF/HTML/图片/音视频
        disp = f"inline; filename*=UTF-8''{quote(m.name)}"
    else:
        disp = f"attachment; filename*=UTF-8''{quote(m.name)}"
    # 副本恒为 PDF：必须按 PDF 返回，否则浏览器会按 octet-stream 下载而非渲染
    media = "application/pdf" if is_copy else _media_type(m.ext)
    return FileResponse(path, media_type=media, headers={"Content-Disposition": disp})


def _media_type(ext: str) -> str:
    return {
        "pdf": "application/pdf", "html": "text/html; charset=utf-8", "htm": "text/html; charset=utf-8",
        "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif",
        "webp": "image/webp", "svg": "image/svg+xml", "mp4": "video/mp4", "webm": "video/webm",
        "mp3": "audio/mpeg", "wav": "audio/wav", "txt": "text/plain; charset=utf-8",
        "md": "text/plain; charset=utf-8", "csv": "text/csv; charset=utf-8",
    }.get(ext, "application/octet-stream")


@router.patch("/{material_id}", response_model=None, summary="资料库：改分类（管理员）")
async def update_material(
    material_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    body = await request.json()
    m = (await db.execute(select(MaterialFile).where(MaterialFile.id == material_id))).scalar_one_or_none()
    if not m:
        raise BizException(BizCode.NOT_FOUND, "资料不存在", http_status=404)
    if isinstance(body, dict) and body.get("category"):
        m.category = str(body["category"])[:32]
    await db.commit()
    return ok(_material_out(m))


@router.delete("/{material_id}", response_model=None, summary="资料库：删除（管理员）")
async def delete_material(
    material_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    m = (await db.execute(select(MaterialFile).where(MaterialFile.id == material_id))).scalar_one_or_none()
    if not m:
        raise BizException(BizCode.NOT_FOUND, "资料不存在", http_status=404)
    path = STORAGE_DIR / m.stored_name
    try:
        if path.exists():
            path.unlink(missing_ok=True)
    except OSError as e:
        # 文件删除失败（权限/占用）不阻断流程：仅提示，可稍后手工清理孤儿文件
        logger.warning(f"磁盘文件删除失败（保留孤儿文件）: {path.name} -> {e}")
    await db.delete(m)
    # 从所有看板引用中摘除
    bs = (await db.execute(select(MaterialBoard))).scalars().all()
    for b in bs:
        if m.id in (b.material_ids or []):
            b.material_ids = [x for x in b.material_ids if x != m.id]
    await db.commit()
    return ok({"deleted": material_id})


# ============== 看板 ==============
@router.post("/boards", response_model=None, summary="资料库：新建看板（管理员）")
async def create_board(request: Request, db: AsyncSession = Depends(get_db)):
    body = await request.json()
    name = str(body.get("name") or "").strip()
    if not name:
        raise BizException(BizCode.PARAM_ERROR, "看板名称必填")
    b = MaterialBoard(
        id=body.get("id") or uuid.uuid4().hex[:20],
        name=name[:128],
        client=str(body.get("client") or "")[:128],
        note=str(body.get("note") or "")[:255],
        material_ids=list(body.get("materialIds") or []),
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(b)
    await db.commit()
    await db.refresh(b)
    return ok(_board_out(b))


@router.patch("/boards/{board_id}", response_model=None, summary="资料库：更新看板（管理员）")
async def update_board(board_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    body = await request.json()
    b = (await db.execute(select(MaterialBoard).where(MaterialBoard.id == board_id))).scalar_one_or_none()
    if not b:
        raise BizException(BizCode.NOT_FOUND, "看板不存在", http_status=404)
    if "name" in body and str(body["name"]).strip():
        b.name = str(body["name"]).strip()[:128]
    if "client" in body:
        b.client = str(body["client"] or "")[:128]
    if "note" in body:
        b.note = str(body["note"] or "")[:255]
    if "materialIds" in body and isinstance(body["materialIds"], list):
        b.material_ids = [str(x) for x in body["materialIds"]]
    await db.commit()
    return ok(_board_out(b))


@router.delete("/boards/{board_id}", response_model=None, summary="资料库：删除看板（管理员）")
async def delete_board(
    board_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(get_current_admin),
):
    b = (await db.execute(select(MaterialBoard).where(MaterialBoard.id == board_id))).scalar_one_or_none()
    if not b:
        raise BizException(BizCode.NOT_FOUND, "看板不存在", http_status=404)
    await db.delete(b)
    await db.commit()
    return ok({"deleted": board_id})
