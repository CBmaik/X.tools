"""小泰智能打招呼：委托情境洞察引擎生成话术。"""

from __future__ import annotations

from typing import Any

from components.ai.xiaotai_insight_engine import build_situation, generate_smart_greeting

# 兼容旧引用
from components.ai.xiaotai_insight_engine import XiaotaiSituation as GreetingContext

__all__ = ["GreetingContext", "build_greeting_context", "pick_greeting"]


def build_greeting_context(host: Any) -> GreetingContext:
    return build_situation(host)


def pick_greeting(host: Any) -> str:
    """根据当前上下文挑选一条不重复的小泰打招呼话术。"""
    situation = build_situation(host)
    return generate_smart_greeting(situation)
