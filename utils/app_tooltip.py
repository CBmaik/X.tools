# -*- coding: utf-8 -*-
"""
应用级悬浮提示统一入口。

全项目仅 MainWindow 创建 Tooltip 实例；其他模块通过本模块解析并展示，
避免局部 new Tooltip 导致多堆栈割裂。
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import QApplication, QWidget

from utils.logger import global_logger

# 场景默认（与 tooltip 瀑布堆叠 TOP_RIGHT 一致）
DEFAULT_DURATION_MS = 3000


def _widget_chain(start: Optional[QWidget]):
    w = start
    while w is not None:
        yield w
        w = w.parentWidget() if hasattr(w, "parentWidget") else None


def get_main_window(start: Optional[QWidget] = None):
    """从 start 向上或 activeWindow 解析持有 app tooltip 的顶层窗口。"""
    for w in _widget_chain(start):
        tip = getattr(w, "tooltip", None)
        if tip is not None and hasattr(tip, "show_tooltip"):
            return w
    app = QApplication.instance()
    if app is not None:
        aw = app.activeWindow()
        if aw is not None:
            for w in _widget_chain(aw):
                tip = getattr(w, "tooltip", None)
                if tip is not None and hasattr(tip, "show_tooltip"):
                    return w
    return None


def resolve_tooltip(start: Optional[QWidget] = None):
    """
    解析主窗口上的唯一 Tooltip 实例；不创建新实例。

    Returns:
        Tooltip | None
    """
    owner = get_main_window(start)
    if owner is not None:
        return getattr(owner, "tooltip", None)
    return None


def notify(
    text,
    *,
    status: str = "default",
    duration: Optional[int] = None,
    position_type=None,
    within_main_window: bool = True,
    start: Optional[QWidget] = None,
) -> bool:
    """
    显示悬浮提示；解析失败时记录 debug 并返回 False。
    """
    if not text or not isinstance(text, str):
        return False
    tip = resolve_tooltip(start)
    if tip is None:
        global_logger.debug("app_tooltip: 无法解析 Tooltip，跳过: %s", text[:80])
        return False
    try:
        kwargs = {
            "text": text,
            "status": status,
            "duration": duration if duration is not None else DEFAULT_DURATION_MS,
            "within_main_window": within_main_window,
        }
        if position_type is not None:
            kwargs["position_type"] = position_type
        tip.show_tooltip(**kwargs)
        return True
    except Exception as e:
        global_logger.debug("app_tooltip notify failed: %s", e)
        return False


def notify_success(text, *, duration=None, start=None, position_type=None) -> bool:
    return notify(
        text, status="success", duration=duration, start=start, position_type=position_type
    )


def notify_error(text, *, duration=None, start=None, position_type=None) -> bool:
    return notify(
        text, status="error", duration=duration, start=start, position_type=position_type
    )


def notify_warning(text, *, duration=None, start=None, position_type=None) -> bool:
    return notify(
        text, status="warning", duration=duration, start=start, position_type=position_type
    )
