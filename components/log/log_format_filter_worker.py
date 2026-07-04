"""后台日志格式化/筛选 worker：把 O(n) 筛选 + 逐行格式化移出主线程。

主线程提交 (filter_id, raw_logs, filter_type, dev_key_filter, search_keyword)，
worker 在后台跑筛选（复用 filter_engine 纯逻辑）+ 格式化（plain_log_formatter），
emit formatted(DictWrapper) 携带 {filter_id, entries, display_texts}。
主线程校验 filter_id（stale 守卫）后 apply diff 到 LogListModel。
"""

from __future__ import annotations

import json
import re
from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

from utils.async_task import DictWrapper
from utils.async_utils import run_async
from utils.log.config import config


def _filter_logs(logs, filter_type, search_keyword, dev_key_filter="全部"):
    """单次遍历筛选（纯函数，无副作用到 self）。复用 filter_engine 逻辑。"""
    if not logs:
        return []

    search_lower = search_keyword.lower() if search_keyword else ""
    dev_key_all = (dev_key_filter == "全部" or not dev_key_filter)
    filtered = []

    for log in logs:
        try:
            if filter_type == "发布日志" and log.get("type") != "publish":
                continue
            if filter_type == "订阅日志" and log.get("type") != "subscribe":
                continue

            if search_lower:
                ml = log.get("message_lower")
                if ml is None:
                    msg = log.get("message", "")
                    ml = (
                        msg.lower()
                        if isinstance(msg, str)
                        else (str(msg).lower() if msg is not None else "")
                    )
                    log["message_lower"] = ml
                if search_lower not in ml:
                    continue

            if not dev_key_all:
                log_dev_key = _extract_dev_key_from_log(log)
                if log_dev_key != dev_key_filter:
                    continue

            filtered.append(log)
        except Exception:
            continue

    return filtered


def _extract_dev_key_from_log(log) -> str:
    if "dev_key_cached" in log:
        return log["dev_key_cached"] or ""

    out = ""
    try:
        message = log.get("message", "")
        if not message or not isinstance(message, str):
            log["dev_key_cached"] = ""
            return ""

        try:
            parsed_msg = json.loads(message)
            if isinstance(parsed_msg, dict) and "devKey" in parsed_msg:
                out = str(parsed_msg["devKey"])
            else:
                out = _find_dev_key(parsed_msg) or ""
        except json.JSONDecodeError:
            match = re.search(r'"devKey"\s*:\s*"([^"]+)"', message)
            if match:
                out = match.group(1)
            else:
                match = re.search(r'"devKey"\s*:\s*([^\s,}\]]+)', message)
                if match:
                    out = match.group(1)
    except Exception:
        out = ""
    finally:
        log["dev_key_cached"] = out
    return out


def _find_dev_key(obj):
    if isinstance(obj, dict):
        if "devKey" in obj:
            return str(obj["devKey"])
        data = obj.get("data")
        if isinstance(data, dict):
            devs = data.get("devs")
            if isinstance(devs, list) and devs and isinstance(devs[0], dict) and "devKey" in devs[0]:
                return str(devs[0]["devKey"])
        for value in obj.values():
            result = _find_dev_key(value)
            if result:
                return result
    elif isinstance(obj, list) and obj:
        return _find_dev_key(obj[0])
    return None


def _format_entries(entries) -> list[str]:
    """逐条格式化为展示文本（截断 2048）。"""
    from components.log.plain_log_formatter import format_log_entry

    return [format_log_entry(log, for_display=True) for log in entries]


def _display_limit() -> int:
    return int(getattr(config, "MAX_LOGS", 600) or 600)


def process_log_snapshot(
    filter_id: int,
    raw_logs: list,
    filter_type: str,
    dev_key_filter: str,
    search_keyword: str,
) -> dict:
    """后台执行：筛选 + 截断到 MAX_LOGS + 格式化。返回 payload dict。"""
    try:
        filtered = _filter_logs(raw_logs, filter_type, search_keyword, dev_key_filter)
        limit = _display_limit()
        if len(filtered) > limit:
            filtered = filtered[-limit:]
        display_texts = _format_entries(filtered)
    except Exception as exc:
        return {
            "filter_id": filter_id,
            "entries": [],
            "display_texts": [],
            "error": str(exc),
        }
    return {
        "filter_id": filter_id,
        "entries": filtered,
        "display_texts": display_texts,
        "error": None,
    }


class LogFormatFilterWorker(QObject):
    """日志格式化/筛选后台 worker（信号回主线程）。"""

    formatted = pyqtSignal(object)  # DictWrapper payload

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)

    def submit(
        self,
        filter_id: int,
        raw_logs: list,
        filter_type: str,
        dev_key_filter: str,
        search_keyword: str,
    ) -> None:
        """提交后台任务（fire-and-forget，结果经 formatted 信号回主线程）。"""
        # 取 raw_logs 的浅拷贝引用快照，避免 worker 运行期间 backing list 增长影响
        snapshot = list(raw_logs) if raw_logs else []

        def _do_work():
            payload = process_log_snapshot(
                filter_id, snapshot, filter_type, dev_key_filter, search_keyword
            )
            try:
                self.formatted.emit(DictWrapper(payload))
            except Exception:
                pass

        run_async(_do_work)
