"""预计算纯文本日志条目（展示层可截断，存储层全量 message）。"""

from __future__ import annotations

from utils.log.config import config


def _display_max_chars() -> int:
    return int(getattr(config, "LOG_PLAIN_DISPLAY_MAX_CHARS", 2048) or 2048)


def format_log_entry(log: dict, *, for_display: bool = True) -> str:
    """将单条日志 dict 格式化为展示文本（保留 message 内换行；展示层可截断）。"""
    ts = log.get("time") or log.get("time_label") or ""
    kind = "PUB" if log.get("type") == "publish" else "SUB"
    body = log.get("message") or ""
    if not isinstance(body, str):
        body = "" if body is None else str(body)

    truncated = False
    if for_display:
        max_chars = _display_max_chars()
        if len(body) > max_chars:
            body = body[:max_chars] + "…"
            truncated = True
        log["_display_truncated"] = truncated
    elif "_display_truncated" not in log:
        log["_display_truncated"] = False

    return f"[{ts}] {kind}  {body}"


def format_log_line(log: dict) -> str:
    """兼容旧调用名。"""
    return format_log_entry(log)


def format_logs_text(logs: list[dict], *, for_display: bool = True) -> str:
    """批量拼接日志为单一 plain text 文档。"""
    if not logs:
        return ""
    return "\n".join(format_log_entry(log, for_display=for_display) for log in logs)
