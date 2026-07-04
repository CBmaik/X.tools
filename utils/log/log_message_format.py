"""MQTT 日志入队与展示共用的消息序列化（紧凑、无 indent，降低 UI 格式/测高开销）。"""
from __future__ import annotations

import json
from typing import Any


def format_log_message_body(message: Any, *, max_chars: int = 0) -> str:
    """
    将消息体转为日志字符串。

    - dict/list：紧凑 JSON（无 indent），避免日志区多行膨胀与重复 json.loads/着色
    - str：原样返回
    """
    if isinstance(message, str):
        text = message
    else:
        try:
            text = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError):
            text = str(message)
    if max_chars > 0 and len(text) > max_chars:
        return f"{text[:max_chars]}… (共 {len(text)} 字符，已截断入队)"
    return text
