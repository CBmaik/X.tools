from __future__ import annotations

from typing import Callable

from utils.design_tokens import color, primary_rgba, state_layer_hover
from utils.xiaotai.support.theme import global_theme_manager


class GlobalStyleManager:
    def __init__(self):
        self._stylesheets = {}
    
    def get_stylesheet(self, name: str) -> str:
        return self._stylesheets.get(name, "")
    
    def set_stylesheet(self, name: str, content: str) -> None:
        self._stylesheets[name] = content


global_style_manager = GlobalStyleManager()


def _c(name: str, dark: bool | None = None) -> str:
    if dark is None:
        dark = global_theme_manager.is_dark
    if dark:
        LIGHTER_COLORS = {
            "surface-elevated": "#2E3A44",
            "surface-inset": "#263038",
            "border-subtle": "#3A4550",
        }
        return LIGHTER_COLORS.get(name, color(name, dark=True))
    return color(name, dark=False)


def _dark() -> bool:
    return global_theme_manager.is_dark


def apply_style_if_alive(widget, style_fn: Callable[[], str]) -> None:
    """安全地为可能已销毁的 widget 应用样式。
    
    Args:
        widget: 目标 widget
        style_fn: 返回样式字符串的函数
    """
    if widget is None:
        return
    try:
        widget.setStyleSheet(style_fn())
    except RuntimeError:
        pass


def popup_style() -> str:
    return f"""
    background-color: {_c('surface-elevated')};
    border: 1px solid {_c('border-subtle')};
    border-radius: 8px;
    """


def input_area_style() -> str:
    return f"""
    QFrame {{
        background-color: {_c('surface-inset')};
        border: 1px solid {_c('border-subtle')};
        border-radius: 8px;
    }}
    """


def input_style() -> str:
    return f"""
    QLineEdit {{
        background-color: transparent;
        border: none;
        padding: 8px 10px;
        color: {_c('foreground')};
        font-size: 13px;
        selection-background-color: {_c('selection-bg')};
    }}
    QLineEdit:focus {{
        outline: none;
    }}
    """


def btn_primary_style() -> str:
    return f"""
    QPushButton {{
        background-color: {_c('primary')};
        border: none;
        border-radius: 6px;
        padding: 6px 16px;
        color: {_c('on-primary')};
        font-size: 13px;
        font-weight: 500;
        min-width: 54px;
    }}
    QPushButton:hover {{
        background-color: {_c('primary-hover')};
    }}
    QPushButton:disabled {{
        background-color: {_c('border-subtle')};
    }}
    """


def btn_close_style() -> str:
    return f"""
    QPushButton {{
        color: {_c('muted')};
        background: transparent;
        border: none;
        padding: 4px;
        border-radius: 4px;
        font-size: 14px;
        min-width: 24px;
        min-height: 24px;
    }}
    QPushButton:hover {{
        color: {_c('foreground')};
        background-color: {state_layer_hover(dark=_dark())};
    }}
    """


def btn_chip_style() -> str:
    return f"""
    QPushButton {{
        background-color: {_c('surface-inset')};
        color: {_c('muted')};
        border: none;
        padding: 3px 8px;
        border-radius: 4px;
        font-size: 12px;
        min-width: 32px;
    }}
    QPushButton:hover {{
        color: {_c('foreground')};
    }}
    """


def btn_text_style() -> str:
    return f"""
    QPushButton {{
        background: transparent;
        border: none;
        padding: 4px 8px;
        color: {_c('muted')};
        font-size: 12px;
    }}
    QPushButton:hover {{
        color: {_c('foreground')};
        background-color: {state_layer_hover(dark=_dark())};
    }}
    """


def reply_area_style() -> str:
    return f"""
    QTextEdit {{
        background: transparent;
        border: none;
        color: {_c('foreground')};
        font-size: 13px;
        line-height: 1.5;
        padding: 8px;
        selection-background-color: {_c('selection-bg')};
    }}
    QTextEdit:focus {{
        outline: none;
    }}
    """


def status_style() -> str:
    return f"""
    QLabel {{
        background-color: {primary_rgba(0.10 if _dark() else 0.15)};
        color: {_c('primary')};
        padding: 2px 6px;
        border-radius: 4px;
        font-size: 11px;
    }}
    """


def text_primary_style() -> str:
    return f"""
    QLabel {{
        color: {_c('foreground')};
        font-size: 14px;
        font-weight: 600;
        background: transparent;
    }}
    """


def text_secondary_style() -> str:
    return f"""
    QLabel {{
        color: {_c('muted')};
        font-size: 11px;
        background: transparent;
    }}
    """


def divider_style() -> str:
    return f"""
    QFrame {{
        background-color: {_c('border-subtle')};
        height: 1px;
    }}
    """


def xiaotai_popup_stylesheet(popup_type: str = "input") -> str:
    return f"""
    #{popup_type.capitalize()}Popup {{
        {popup_style()}
        padding: 8px;
    }}
    """


# ====================
# 向后兼容包装函数（已弃用）
# ====================

def xiaotai_input_popup_stylesheet() -> str:
    """Deprecated: Use xiaotai_popup_stylesheet('input') instead."""
    return xiaotai_popup_stylesheet("input")


def xiaotai_reply_popup_stylesheet() -> str:
    """Deprecated: Use xiaotai_popup_stylesheet('reply') instead."""
    return xiaotai_popup_stylesheet("reply")


def xiaotai_surface_style(hover: bool = False) -> str:
    """Deprecated: Use input_area_style() instead."""
    return input_area_style()


def xiaotai_popup_chip_style() -> str:
    """Deprecated: Use btn_chip_style() instead."""
    return btn_chip_style()


def xiaotai_popup_close_btn_style() -> str:
    """Deprecated: Use btn_close_style() instead."""
    return btn_close_style()


def xiaotai_popup_line_input_style() -> str:
    """Deprecated: Use input_style() instead."""
    return input_style()


def xiaotai_popup_primary_btn_style() -> str:
    """Deprecated: Use btn_primary_style() instead."""
    return btn_primary_style()


def xiaotai_popup_reply_style() -> str:
    """Deprecated: Use reply_area_style() instead."""
    return reply_area_style()


def xiaotai_popup_status_chip_style() -> str:
    """Deprecated: Use status_style() instead."""
    return status_style()


def xiaotai_popup_stop_btn_style() -> str:
    """Deprecated: Use btn_text_style() instead."""
    return btn_text_style()


def xiaotai_popup_text_style(primary: bool = True) -> str:
    """Deprecated: Use text_primary_style() or text_secondary_style() instead."""
    return text_primary_style() if primary else text_secondary_style()


def xiaotai_popup_divider_style() -> str:
    """Deprecated: Use divider_style() instead."""
    return divider_style()