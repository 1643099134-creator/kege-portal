r"""kege_portal.db 数据库备份工具

用法：
    ./.venv/Scripts/python.exe backup_db.py            # 立即备份一次
    ./.venv/Scripts/python.exe backup_db.py --keep 10  # 自定义保留份数（默认 30）

- 使用 SQLite 在线备份 API（backup），数据库正在被写入时也能拿到一致快照
- 备份存放：services/api/backups/kege_portal_YYYYMMDD_HHMMSS.db
- 自动清理旧备份，只保留最近 N 份

定时备份（Windows 任务计划程序，每天 02:00）：
    schtasks /Create /TN "kege-portal-backup" /SC DAILY /ST 02:00 /TR ^
      "\"C:\...\.venv\Scripts\python.exe\" \"C:\...\services\api\backup_db.py\""
（把两个路径换成实际路径；或交给运维用 cron/容器 sidecar 执行同一脚本）
"""
import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

DB = Path(__file__).resolve().parent / "kege_portal.db"
BACKUP_DIR = Path(__file__).resolve().parent / "backups"


def backup(keep: int = 30) -> Path:
    if not DB.exists():
        print(f"[backup] 找不到数据库：{DB}")
        sys.exit(1)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"kege_portal_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"

    src = sqlite3.connect(str(DB))
    dst = sqlite3.connect(str(target))
    with dst:
        src.backup(dst)          # 在线备份：一致性好，不锁库
    dst.close()
    src.close()
    print(f"[backup] 已备份 -> {target} ({target.stat().st_size / 1024:.0f} KB)")

    # 清理旧备份，只保留最近 keep 份
    olds = sorted(BACKUP_DIR.glob("kege_portal_*.db"))
    for old in olds[:-keep] if keep > 0 else []:
        old.unlink()
        print(f"[backup] 清理旧备份：{old.name}")
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=30, help="保留最近 N 份备份（默认 30）")
    args = ap.parse_args()
    backup(args.keep)
