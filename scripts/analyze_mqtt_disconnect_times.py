"""扫描应用日志，统计 MQTT Broker 异常断线时刻分布。

用法:
    python scripts/analyze_mqtt_disconnect_times.py [LOG_DIR_OR_FILE ...]

默认扫描项目 logs/ 目录下 app_*.log 及轮转备份。
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOG_DIR = ROOT / "logs"

# 2026-07-07 01:12:56,123 ...
TS_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?:,\d+)?"
)
DISCONNECT_PATTERNS = (
    re.compile(r"Broker 异常断线 rc=(\d+)", re.I),
    re.compile(r"MQTT Unexpected Disconnect \(rc=(\d+)\)", re.I),
    re.compile(r"MQTT断线会话摘要 rc=(\d+)", re.I),
)


def _iter_log_paths(targets: list[Path]) -> list[Path]:
    paths: list[Path] = []
    for target in targets:
        if target.is_file():
            paths.append(target)
            continue
        if not target.is_dir():
            continue
        for pattern in ("app_*.log", "app_*.log.*"):
            paths.extend(sorted(target.glob(pattern)))
    seen: set[Path] = set()
    unique: list[Path] = []
    for p in paths:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            unique.append(p)
    return unique


def _scan_file(path: Path) -> list[dict]:
    hits: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"WARN: 无法读取 {path}: {exc}", file=sys.stderr)
        return hits
    for line in text.splitlines():
        ts_match = TS_RE.match(line)
        if not ts_match:
            continue
        for pat in DISCONNECT_PATTERNS:
            m = pat.search(line)
            if not m:
                continue
            rc = int(m.group(1))
            ts_str = ts_match.group(1)

            hits.append(
                {
                    "file": path.name,
                    "timestamp": ts_str,
                    "hour_minute": ts_str[11:16] if len(ts_str) >= 16 else "??:??",
                    "rc": rc,
                    "line": line.strip()[:200],
                }
            )
            break
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="统计 MQTT 异常断线时刻分布")
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="日志文件或目录（默认 logs/）",
    )
    args = parser.parse_args(argv)
    targets = args.paths if args.paths else [DEFAULT_LOG_DIR]
    log_paths = _iter_log_paths(targets)
    if not log_paths:
        print("未找到 app_*.log 文件。", file=sys.stderr)
        return 1

    all_hits: list[dict] = []
    by_file: dict[str, list[dict]] = defaultdict(list)
    for path in log_paths:
        hits = _scan_file(path)
        all_hits.extend(hits)
        by_file[path.name].extend(hits)

    print(f"扫描 {len(log_paths)} 个日志文件，共 {len(all_hits)} 条断线相关记录\n")

    if not all_hits:
        print("未发现 Broker 异常断线 / Unexpected Disconnect / 断线会话摘要 记录。")
        return 0

    minute_counter = Counter(h["hour_minute"] for h in all_hits)
    rc_counter = Counter(h["rc"] for h in all_hits)

    print("=== 按 HH:MM 分布（全文件） ===")
    for minute, count in minute_counter.most_common():
        print(f"  {minute}  {count}")

    print("\n=== 按 rc 分布 ===")
    for rc, count in sorted(rc_counter.items()):
        print(f"  rc={rc}  {count}")

    print("\n=== 按文件明细 ===")
    for fname in sorted(by_file.keys()):
        hits = by_file[fname]
        if not hits:
            continue
        print(f"\n--- {fname} ({len(hits)} 条) ---")
        for h in hits:
            print(f"  {h['timestamp']}  rc={h['rc']}  {h['line'][:120]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
