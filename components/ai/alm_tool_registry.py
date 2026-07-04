"""ALM 工具路由 — MQTT 模式设备命令支持。"""

from __future__ import annotations

from typing import Any

from components.ai.alm_query_slots import AlmQuerySlots, empty_slots


def should_handle_as_data_query(prompt: str, history: list[dict[str, str]] | None = None) -> bool:
    """
    判断是否为数据查询/设备命令
    
    Args:
        prompt: 用户输入的提示文本
        history: 对话历史
        
    Returns:
        是否应该作为数据查询处理
    """
    from utils.xiaotai.tools.intent_recognizer import intent_recognizer
    
    # 使用意图识别器判断是否为设备相关意图
    if intent_recognizer.is_device_intent(prompt):
        return True
    
    return False


def is_weekly_report_query(prompt: str) -> bool:
    return False


def compact_results_for_prompt(tool_runs: list[dict[str, Any]] | None) -> str:
    return "[]"


def tool_plan_status_label(tools: list[Any] | None) -> str:
    return "正在查询…"
