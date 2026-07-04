"""安全清理工作区可再生体积：缓存、旧日志、MQTT 库碎片。

不影响源码、用户 MessageBody 设备库与 config 页签配置。
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "mqtt_messages.db"
LOG_DIR = ROOT / "logs"
CACHE_DIRS = (
    ROOT / "__pycache__",
    ROOT / ".pytest_cache",
    ROOT / ".ruff_cache",
)


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    if path.is_file():
        return path.stat().st_size
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def _human(n: int) -> str:
    return f"{n / 1024 / 1024:.2f} MB"


def vacuum_mqtt_db(db_path: Path = DEFAULT_DB) -> tuple[int, int]:
    """压缩 mqtt_messages.db，返回 (before_bytes, after_bytes)。"""
    if not db_path.is_file():
        return 0, 0
    before = db_path.stat().st_size
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("VACUUM")
        conn.commit()
    finally:
        conn.close()
    after = db_path.stat().st_size
    return before, after


def prune_logs(log_dir: Path = LOG_DIR, keep_days: int = 7) -> int:
    """删除早于 keep_days 的 .log 文件，返回释放字节数。"""
    if not log_dir.is_dir():
        return 0
    cutoff = time.time() - keep_days * 86400
    freed = 0
    for path in log_dir.glob("*.log"):
        try:
            if path.stat().st_mtime < cutoff:
                size = path.stat().st_size
                path.unlink()
                freed += size
        except OSError:
            pass
    return freed


def prune_caches() -> int:
    """删除 __pycache__ / .pytest_cache / .ruff_cache。"""
    freed = 0
    for base in (ROOT,):
        for dirpath, dirnames, _filenames in os.walk(base):
            dirnames[:] = [
                d
                for d in dirnames
                if d not in {".git", "MessageBody", "data"}
            ]
            for name in list(dirnames):
                if name in {"__pycache__", ".pytest_cache", ".ruff_cache"}:
                    target = Path(dirpath) / name
                    freed += _dir_size(target)
                    shutil.rmtree(target, ignore_errors=True)
                    dirnames.remove(name)
    for path in CACHE_DIRS:
        if path.exists():
            freed += _dir_size(path)
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
    return freed


def remove_tree(path: Path) -> int:
    if not path.exists():
        return 0
    size = _dir_size(path)
    shutil.rmtree(path, ignore_errors=True)
    return size


def main() -> int:
    parser = argparse.ArgumentParser(description="Prune regenerable workspace bulk")
    parser.add_argument("--caches", action="store_true", help="Remove Python/test caches")
    parser.add_argument("--logs", action="store_true", help="Remove logs older than --keep-days")
    parser.add_argument("--db", action="store_true", help="VACUUM data/mqtt_messages.db")
    parser.add_argument("--all", action="store_true", help="All cleanup tasks")
    parser.add_argument("--keep-days", type=int, default=7, help="Log retention days (default 7)")
    parser.add_argument("--dry-run", action="store_true", help="Report only, do not delete")
    args = parser.parse_args()

    if args.all:
        args.caches = args.logs = args.db = True

    if not any((args.caches, args.logs, args.db)):
        parser.print_help()
        return 1

    total_freed = 0
    print(f"Workspace: {ROOT}")

    if args.dry_run:
        if args.caches:
            print(f"  [dry-run] caches  (scan __pycache__, .pytest_cache, .ruff_cache)")
        if args.logs:
            print(f"  [dry-run] logs    (older than {args.keep_days}d in logs/)")
        if args.db and DEFAULT_DB.is_file():
            print(f"  [dry-run] db      {_human(DEFAULT_DB.stat().st_size)} (VACUUM)")
        return 0

    if args.caches:
        freed = prune_caches()
        total_freed += freed
        print(f"  removed caches     freed {_human(freed)}")

    if args.logs:
        freed = prune_logs(keep_days=args.keep_days)
        total_freed += freed
        print(f"  pruned old logs    freed {_human(freed)}")

    if args.db:
        before, after = vacuum_mqtt_db()
        freed = max(0, before - after)
        total_freed += freed
        if before:
            print(
                f"  vacuum mqtt db     {_human(before)} → {_human(after)} "
                f"(freed {_human(freed)})"
            )
        else:
            print("  vacuum mqtt db     (skipped, no database)")

    print(f"\nTotal freed: {_human(total_freed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
