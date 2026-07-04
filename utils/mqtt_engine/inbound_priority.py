"""入站消息优先级分类（enqueue 时轻量解析 opt）。"""

from __future__ import annotations

import re

PRIORITY_HIGH = 0
PRIORITY_MEDIUM = 1
PRIORITY_LOW = 2

_OPT_RE = re.compile(rb'"opt"\s*:\s*(\d+)')
_PEEK_BYTES = 4096


def classify_inbound_priority(msg) -> int:
    """根据 payload 中的 opt 字段返回优先级（HIGH/MEDIUM/LOW）。"""
    payload = getattr(msg, "payload", b"") or b""
    snippet = payload[:_PEEK_BYTES]
    match = _OPT_RE.search(snippet)
    if not match:
        return PRIORITY_LOW
    try:
        opt = int(match.group(1))
    except (TypeError, ValueError):
        return PRIORITY_LOW
    if opt in (8, 9):
        return PRIORITY_HIGH
    if opt == 3:
        return PRIORITY_MEDIUM
    return PRIORITY_LOW
