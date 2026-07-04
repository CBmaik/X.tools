"""BI 看板上下文 stub — X.tools 无 BI 页，全部返回空/False。"""

from __future__ import annotations

from typing import Any

BI_ASSISTANT_SYSTEM_PROMPT = ""


def resolve_bi_dashboard_context(host: Any | None = None) -> dict[str, Any]:
    return {"on_bi_page": False}


def format_bi_dashboard_hint(context: dict[str, Any] | None) -> str:
    return ""


def should_use_bi_dashboard_chat(host: Any | None, prompt: str) -> bool:
    return False
