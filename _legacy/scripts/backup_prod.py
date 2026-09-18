r"""kege-portal 生产数据统一备份（Postgres 数据库 + 资料文件）

用法：
    .venv/Scripts/python.exe backup_prod.py              # 立即备份一次
    .venv/Scripts/python.exe backup_prod.py --keep 14    # 自定义保留天数（默认 14 天）

备份内容：
    1. Postgres 数据库（docker exec kege-postgres pg_dump，完整 SQL）
    2. 资料文件目录 services/api/data/materials/（打包 zip）
存放：
    kege-portal/backups/ 下，按日期命名
定时：
    已注册 Windows 计划任务 "kege-portal-daily-backup"（每天 02:00）
恢复：
    数据库：docker exec -i kege-postgres psql -U kege -d kege_portal < xxx.sql
    文件：解压 zip 覆盖回 services/api/data/materials/
"""
import argparse
import subprocess
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent   # kege-portal/
BACKUP_DIR = ROOT / "backups"
KEEP_DAYS = 14
COMPOSE_DIR = ROOT


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"命令失败: {cmd}\n{r.stderr.decode(errors='ignore')[:300]}")
    return r.stdout


def backup():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    made = []

    # 1) Postgres 数据库
    try:
        sql = run(["docker", "exec", "kege-postgres", "pg_dump", "-U", "kege", "kege_portal"])
        db_file = BACKUP_DIR / f"db_{ts}.sql"
        db_file.write_bytes(sql)
        made.append(("数据库", db_file, len(sql)))
    except Exception as e:
        print(f"[警告] Postgres 备份失败（容器未运行？）: {e}")

    # 2) 资料文件
    mat_dir = ROOT / "services" / "api" / "data" / "materials"
    if mat_dir.exists():
        zip_file = BACKUP_DIR / f"materials_{ts}.zip"
        with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as z:
            for f in mat_dir.rglob("*"):
                if f.is_file():
                    z.write(f, f.relative_to(mat_dir))
        made.append(("资料文件", zip_file, zip_file.stat().st_size))

    for label, path, size in made:
        print(f"[备份] {label}: {path.name} ({size / 1024:.0f} KB)")
    if not made:
        print("[错误] 什么都没备份成")
        return

    # 3) 清理过期备份
    cutoff = datetime.now() - timedelta(days=KEEP_DAYS)
    removed = 0
    for f in BACKUP_DIR.glob("*"):
        if f.is_file() and f.stat().st_mtime < cutoff.timestamp():
            f.unlink()
            removed += 1
    print(f"[清理] 删除 {KEEP_DAYS} 天前的旧备份 {removed} 个")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=KEEP_DAYS)
    args = ap.parse_args()
    KEEP_DAYS = args.keep
    backup()
