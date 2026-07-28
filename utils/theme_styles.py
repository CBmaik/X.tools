"""主题感知的共享 QSS 与 apply/refresh 辅助。"""

from __future__ import annotations

import re
import weakref
from contextlib import contextmanager
from typing import Callable, TypeVar

from PyQt6.QtWidgets import QWidget

from utils.design_tokens import color, font_stack, radius, state_layer_hover, state_layer_pressed
from utils.theme_palette import (
    is_app_dark,
    surface_primary,
    text_muted,
    text_primary,
    text_secondary,
)

_THEME_STYLE_KEY = "_theme_style_key"
_THEMED_WIDGET_REGISTRY: weakref.WeakSet[QWidget] = weakref.WeakSet()
_stylesheet_batch: dict[tuple, str] | None = None

_F = TypeVar("_F", bound=Callable[..., str])


@contextmanager
def stylesheet_batch():
    """主题切换期间 memoize QSS 生成，避免同一 pass 内重复拼接字符串。"""
    global _stylesheet_batch
    token = _stylesheet_batch
    _stylesheet_batch = {}
    try:
        yield
    finally:
        _stylesheet_batch = token


def call_stylesheet(fn: _F, /, *args, **kwargs) -> str:
    """在 batch 内缓存 stylesheet builder 的返回值。"""
    if _stylesheet_batch is None:
        return fn(*args, **kwargs)
    key = (fn.__qualname__, args, tuple(sorted(kwargs.items())))
    cached = _stylesheet_batch.get(key)
    if cached is not None:
        return cached
    result = fn(*args, **kwargs)
    _stylesheet_batch[key] = result
    return result


def surface_chip() -> str:
    if is_app_dark():
        return color("input-bg", dark=True)
    return color("surface-elevated", dark=False)


def surface_chip_hover() -> str:
    if is_app_dark():
        return color("surface-elevated", dark=True)
    return color("surface-inset", dark=False)


def chip_border() -> str:
    return "transparent"


def chip_border_hover() -> str:
    return "transparent"


def on_accent_text() -> str:
    return color("on-primary", dark=is_app_dark())


def subtle_hover_bg() -> str:
    return state_layer_hover()


def subtle_pressed_bg() -> str:
    return state_layer_pressed()


def edit_field_bg() -> str:
    return color("input-bg", dark=is_app_dark())


def edit_field_bg_hover() -> str:
    return color("input-bg-hover", dark=is_app_dark())


def edit_popup_bg() -> str:
    return color("surface-elevated", dark=is_app_dark())


def edit_popup_border() -> str:
    return color("border", dark=is_app_dark())


def edit_popup_item_hover_bg() -> str:
    return "rgba(13, 148, 136, 0.18)" if is_app_dark() else "rgba(13, 148, 136, 0.12)"


def edit_popup_item_selected_bg() -> str:
    return "rgba(13, 148, 136, 0.35)" if is_app_dark() else "rgba(13, 148, 136, 0.22)"


def edit_field_border() -> str:
    return "transparent"


def edit_field_border_hover() -> str:
    return "transparent"


def _datetime_accent() -> str:
    """日期时间控件选中/聚焦强调色（与应用主色一致）。"""
    return color("primary", dark=is_app_dark())


def apply_themed_style(widget: QWidget, style_key: str) -> None:
    stylesheet = themed_stylesheet(style_key)
    if not stylesheet:
        return
    widget.setStyleSheet(stylesheet)
    widget.setProperty(_THEME_STYLE_KEY, style_key)
    _THEMED_WIDGET_REGISTRY.add(widget)


def _apply_style_to_widget(widget: QWidget) -> None:
    key = widget.property(_THEME_STYLE_KEY)
    if not key:
        return
    sheet = themed_stylesheet(str(key))
    if sheet:
        widget.setStyleSheet(sheet)


def _refresh_themed_registry(root: QWidget | None = None) -> None:
    """刷新 WeakSet 注册表中的主题控件（无需 findChildren）。"""
    for widget in list(_THEMED_WIDGET_REGISTRY):
        try:
            if root is not None and widget is not root and not root.isAncestorOf(widget):
                continue
            _apply_style_to_widget(widget)
        except RuntimeError:
            continue


def _page_title_stylesheet() -> str:
    from utils.theme_palette import title_label_stylesheet

    return title_label_stylesheet()


def _page_divider_stylesheet() -> str:
    from utils.theme_palette import divider_color

    return f"background-color: {divider_color()}; height: 0.5px;"


def _update_log_page_stylesheet() -> str:
    from utils.theme_palette import page_surface_stylesheet

    radius = (
        "border-top-left-radius: 4px; border-top-right-radius: 4px; "
        "border-bottom-left-radius: 4px; border-bottom-right-radius: 4px;"
    )
    return page_surface_stylesheet(radius=radius)


def themed_stylesheet(style_key: str, **kwargs) -> str:
    cache_key = (style_key, tuple(sorted(kwargs.items())))
    if _stylesheet_batch is not None:
        cached = _stylesheet_batch.get(cache_key)
        if cached is not None:
            return cached

    builders = {
        "primary_action": primary_action_stylesheet,
        "danger_action": danger_action_stylesheet,
        "neutral_action": neutral_action_stylesheet,
        "chip_action": chip_action_stylesheet,
        "success_action": success_action_stylesheet,
        "import_chip": import_chip_stylesheet,
        "page_inner_tab": page_inner_tab_stylesheet,
        "page_inner_capsule_indicator": page_inner_capsule_indicator_stylesheet,
        "inline_search_field": inline_search_field_stylesheet,
        "inline_search_clear": inline_search_clear_stylesheet,
        "count_label": count_label_stylesheet,
        "add_row_button": add_row_button_stylesheet,
        "body_label": body_label_stylesheet,
        "caption_label": caption_label_stylesheet,
        "compact_field": compact_field_stylesheet,
        "compact_button": compact_button_stylesheet,
        "ghost_link_button": ghost_link_button_stylesheet,
        "table_action_link": table_action_link_stylesheet,
        "table_action_primary": table_action_primary_stylesheet,
        "table_action_danger": table_action_danger_stylesheet,
        "table_action_neutral": table_action_neutral_stylesheet,
        "edit_lineedit": edit_lineedit_stylesheet,
        "edit_textedit": edit_textedit_stylesheet,
        "pagination_button": pagination_button_stylesheet,
        "device_toolbar_icon": device_toolbar_icon_stylesheet,
        "device_toolbar_menu": device_toolbar_menu_stylesheet,
        "device_toolbar_add": device_toolbar_add_stylesheet,
        "tab_add_button": tab_add_button_stylesheet,
        "tab_close_button": tab_close_button_stylesheet,
        "mqtt_custom_send": mqtt_custom_send_button_stylesheet,
        "device_list_menu": device_list_menu_stylesheet,
        "status_bar": status_bar_container_stylesheet,
        "status_bar_primary": status_bar_primary_label_stylesheet,
        "status_bar_secondary": status_bar_secondary_label_stylesheet,
        "status_bar_muted": status_bar_muted_label_stylesheet,
        "status_bar_sep": status_bar_separator_stylesheet,
        "page_title": _page_title_stylesheet,
        "page_inner_tab_bar": page_inner_tab_bar_stylesheet,
        "page_divider": _page_divider_stylesheet,
        "page_empty_state_caption": page_empty_state_caption_stylesheet,
        "page_empty_state_fallback": page_empty_state_fallback_stylesheet,
        "loading_overlay_label": loading_overlay_label_stylesheet,
        "section_title": section_title_stylesheet,
        "simple_table": simple_table_stylesheet,
        "result_pass": result_pass_stylesheet,
        "result_fail": result_fail_stylesheet,
        "embedded_scroll_area": embedded_scroll_area_stylesheet,
        "markdown_reader": markdown_reader_stylesheet,
        "update_log_page": _update_log_page_stylesheet,
    }
    builder = builders.get(style_key)
    if builder is None:
        return ""
    if style_key == "edit_combobox":
        result = edit_combobox_stylesheet(kwargs.get("arrow_path", ""))
    else:
        result = builder()
    if _stylesheet_batch is not None:
        _stylesheet_batch[cache_key] = result
    return result


def refresh_themed_widgets(root: QWidget | None = None) -> None:
    """优先刷新注册表中的主题控件；root 下未注册者仍兜底 findChildren。"""
    _refresh_themed_registry(root)

    if root is None:
        return

    for widget in root.findChildren(QWidget):
        if widget in _THEMED_WIDGET_REGISTRY:
            continue
        _apply_style_to_widget(widget)


_BTN_FONT = font_stack("ui")


def _plain_text_stylesheet(
    color: str,
    *,
    font_size: int | str = 12,
    font_weight: str = "normal",
    padding: str = "0",
    background: str = "transparent",
    margin: str | None = None,
) -> str:
    size = f"{font_size}px" if isinstance(font_size, int) else str(font_size)
    parts = [
        f"color: {color};",
        f"font-size: {size};",
        f"font-weight: {font_weight};",
        f"padding: {padding};",
        f"background: {background};",
    ]
    if margin is not None:
        parts.append(f"margin: {margin};")
    return "\n        ".join(parts)


def _qlabel_stylesheet(text_color_val: str, **kwargs) -> str:
    return f"QLabel {{\n        {_plain_text_stylesheet(text_color_val, **kwargs)}\n    }}"


def _solid_action_button_stylesheet(
    bg: str,
    hover: str,
    pressed: str,
    *,
    disabled: str | None = None,
    weight: str = "600",
) -> str:
    if disabled is None:
        disabled = "rgba(255, 255, 255, 0.12)" if is_app_dark() else "#f1f1f1"
    text_color = on_accent_text()
    return f"""
        QPushButton {{
            background-color: {bg};
            color: {text_color};
            border: none;
            border-radius: 8px;
            padding: 6px 14px;
            font-size: 12px;
            font-family: {_BTN_FONT};
            font-weight: {weight};
        }}
        QPushButton:hover {{
            background-color: {hover};
        }}
        QPushButton:pressed {{
            background-color: {pressed};
        }}
        QPushButton:disabled {{
            background-color: {disabled};
            color: {text_color};
        }}
    """


def primary_action_stylesheet() -> str:
    if is_app_dark():
        bg, hover, pressed = "#0D9488", "#14B8A6", "#0F766E"
    else:
        bg, hover, pressed = "#0D9488", "#0F766E", "#0B6B62"
    return _solid_action_button_stylesheet(bg, hover, pressed)


def danger_action_stylesheet() -> str:
    dark = is_app_dark()
    bg = color("destructive", dark=dark)
    hover = "#F87171" if dark else "#EF4444"
    pressed = "#B91C1C"
    disabled = "rgba(255, 255, 255, 0.12)" if dark else color("muted", dark=False)
    return _solid_action_button_stylesheet(bg, hover, pressed, disabled=disabled)


def neutral_action_stylesheet() -> str:
    pressed = state_layer_pressed()
    return f"""
        QPushButton {{
            background-color: {surface_chip()};
            color: {text_primary()};
            border: none;
            border-radius: 8px;
            padding: 6px 14px;
            font-size: 12px;
            font-family: 'Segoe UI', Arial, sans-serif;
            font-weight: 500;
        }}
        QPushButton:hover {{
            background-color: {surface_chip_hover()};
        }}
        QPushButton:pressed {{
            background-color: {pressed};
        }}
        QPushButton:disabled {{
            background-color: transparent;
            color: {text_muted()};
        }}
    """


def success_action_stylesheet() -> str:
    dark = is_app_dark()
    bg = color("primary", dark=dark)
    hover = color("primary-hover", dark=dark)
    pressed = color("primary-hover", dark=False) if not dark else "#0F766E"
    return _solid_action_button_stylesheet(bg, hover, pressed)


def chip_action_stylesheet() -> str:
    return import_chip_stylesheet()


def import_chip_stylesheet() -> str:
    pressed = "rgba(0, 0, 0, 0.34)" if is_app_dark() else "#e0e0e0"
    border = "none"
    return f"""
        QPushButton {{
            background: {surface_chip()};
            color: {text_primary()};
            border: {border};
            border-radius: {radius('pill')}px;
            font-size: 13px;
            padding: 6px 14px;
        }}
        QPushButton:hover {{
            background: {surface_chip_hover()};
        }}
        QPushButton:pressed {{
            background: {pressed};
        }}
    """


def page_inner_tab_bar_stylesheet() -> str:
    """测点/事件/服务胶囊轨道。"""
    dark = is_app_dark()
    bg = color("surface-elevated", dark=dark)
    border = color("border", dark=dark)
    # 与 PageInnerCapsuleTabBar._TRACK_HEIGHT(40) 对齐：半径 = 高/2
    return f"""
        QWidget#PageInnerCapsuleTrack {{
            background-color: {bg};
            border: 1px solid {border};
            border-radius: 20px;
        }}
    """


def page_inner_capsule_indicator_stylesheet() -> str:
    """选中胶囊由 CapsuleIndicator 自绘；QSS 仅保留透明底，避免盖住 painter。"""
    return """
        QWidget#PageInnerCapsuleIndicator {
            background-color: transparent;
            border: none;
        }
    """


def page_inner_tab_stylesheet() -> str:
    """胶囊轨道上的透明 Tab 按钮：选中态仅改字色，底由 indicator 承担。"""
    inactive = text_muted()
    hover = text_primary()
    active = color("primary", dark=is_app_dark())
    return f"""
        QPushButton {{
            background-color: transparent;
            color: {inactive};
            border: none;
            padding: 0 22px;
            font-size: 14px;
            min-width: 60px;
            min-height: 32px;
            border-radius: 16px;
        }}
        QPushButton:hover {{
            color: {hover};
            background-color: transparent;
        }}
        QPushButton:checked {{
            color: {active};
            font-weight: bold;
            background-color: transparent;
            border: none;
        }}
        QPushButton:checked:hover {{
            color: {active};
            background-color: transparent;
        }}
    """


def inline_search_field_stylesheet() -> str:
    if is_app_dark():
        bg = surface_chip()
        bg_hover = surface_chip_hover()
        bg_focus = color("focus-ring-bg", dark=True)
        border = "none"
        border_focus = "none"
    else:
        bg = color("surface-inset", dark=False)
        bg_hover = color("input-inset-hover", dark=False)
        bg_focus = color("focus-ring-bg", dark=False)
        border = "none"
        border_focus = "none"
    return f"""
        QLineEdit {{
            background: {bg};
            color: {text_primary()};
            border: {border};
            border-radius: {radius('pill')}px;
            font-size: 13px;
            text-align: left;
            /* 左：避开放大镜；右：预留内联清除；提示与输入同左对齐 */
            padding: 6px 28px 6px 34px;
            min-width: 150px;
        }}
        QLineEdit:hover {{
            background: {bg_hover};
        }}
        QLineEdit:focus {{
            outline: none;
            border: {border_focus};
            background: {bg_focus};
        }}
        QLineEdit::placeholder {{
            color: {text_muted()};
            text-align: left;
        }}
    """


def inline_search_clear_stylesheet() -> str:
    """搜索框内部右侧清除 ×：透明轻样式（非外侧胶囊）。"""
    if is_app_dark():
        bg_hover = "rgba(255, 255, 255, 0.08)"
    else:
        bg_hover = "rgba(0, 0, 0, 0.06)"
    return f"""
        QPushButton#InlineSearchClear, QPushButton {{
            background: transparent;
            color: {text_muted()};
            border: none;
            border-radius: 2px;
            font-size: 12px;
            padding: 0;
            margin: 0;
            text-align: center;
        }}
        QPushButton#InlineSearchClear:hover, QPushButton:hover {{
            background: {bg_hover};
            color: {text_primary()};
        }}
        QPushButton#InlineSearchClear:pressed, QPushButton:pressed {{
            background: {bg_hover};
            color: {text_primary()};
        }}
    """


def count_label_stylesheet() -> str:
    """批量操作区「已选中 N 项」计数。"""
    accent = "#98FFD9" if is_app_dark() else "#0F766E"
    return f"""
        QLabel {{
            color: {accent};
            font-size: 12px;
            font-weight: bold;
            padding: 0 8px;
            background: transparent;
        }}
    """


def datetime_picker_container_stylesheet(*, focused: bool = False) -> str:
    border = _datetime_accent() if focused else edit_field_border()
    border_hover = edit_field_border_hover()
    return f"""
        QFrame {{
            background-color: {edit_field_bg()};
            color: {text_primary()};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 0 8px;
        }}
        QFrame:hover {{
            border-color: {border_hover};
            background-color: {edit_field_bg_hover()};
        }}
    """


def datetime_picker_label_stylesheet() -> str:
    return _qlabel_stylesheet(text_primary(), padding="4px 0")


def datetime_picker_popup_stylesheet() -> str:
    return f"""
        QDialog#DateTimePopup {{
            background-color: {surface_primary()};
            border: 1px solid {chip_border()};
            border-radius: 8px;
        }}
    """


def datetime_picker_time_list_stylesheet() -> str:
    handle = "rgba(255, 255, 255, 0.22)" if is_app_dark() else "rgba(0, 0, 0, 0.18)"
    selection_bg = _datetime_accent()
    return f"""
        QListWidget {{
            background-color: {edit_field_bg()};
            color: {text_primary()};
            border: 1px solid {edit_field_border()};
            border-radius: 4px;
            padding: 0;
            outline: none;
        }}
        QListWidget::item {{
            padding: 3px;
            text-align: center;
            height: 20px;
            font-size: 12px;
        }}
        QListWidget::item:selected {{
            background-color: {selection_bg};
            color: #ffffff;
        }}
        QListWidget::item:hover {{
            background-color: {subtle_hover_bg()};
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 4px;
            margin: 2px 0;
        }}
        QScrollBar::handle:vertical {{
            background: {handle};
            border-radius: 2px;
            min-height: 20px;
        }}
        QScrollBar::add-line:vertical,
        QScrollBar::sub-line:vertical {{
            height: 0;
            background: transparent;
        }}
    """


def datetime_picker_calendar_stylesheet(*, calendar_path: str | None = None) -> str:
    """日期时间弹窗内 QCalendarWidget。"""
    if not calendar_path:
        from utils.surface_styles import combo_down_arrow_path

        calendar_path = combo_down_arrow_path()
    calendar_path = calendar_path.replace("\\", "/")
    field_border = edit_field_border()
    text = text_primary()
    bg = edit_field_bg()
    return f"""
        QCalendarWidget {{
            background: {surface_primary()};
            color: {text};
            border: none;
        }}
        QCalendarWidget QWidget {{
            alternate-background-color: transparent;
            color: {text};
        }}
        QCalendarWidget QAbstractItemView {{
            border: none;
            outline: none;
            background: {surface_primary()};
            selection-background-color: {_datetime_accent()};
            selection-color: #ffffff;
        }}
        QCalendarWidget QHeaderView {{
            border: none;
            background: transparent;
        }}
        QCalendarWidget QSpinBox,
        QCalendarWidget QComboBox {{
            background: {bg};
            color: {text};
            border: 1px solid {field_border};
            border-radius: 4px;
            padding: 2px 4px;
        }}
        QCalendarWidget QComboBox::drop-down {{
            border: none;
        }}
        QCalendarWidget QComboBox::down-arrow {{
            image: url({calendar_path});
            width: 12px;
            height: 12px;
        }}
        QCalendarWidget QToolButton {{
            background: transparent;
            color: {text};
            border: none;
            border-radius: 4px;
            padding: 2px;
        }}
        QCalendarWidget QToolButton:hover {{
            background: {subtle_hover_bg()};
        }}
    """


def add_row_button_stylesheet() -> str:
    return f"""
        QPushButton {{
            background: transparent;
            color: {text_secondary()};
            border: none;
            border-radius: 4px;
            padding: 4px 12px;
            font-size: 12px;
            min-height: 24px;
        }}
        QPushButton:hover {{
            background: {subtle_hover_bg()};
        }}
        QPushButton:pressed {{
            background: {subtle_pressed_bg()};
        }}
    """


def body_label_stylesheet() -> str:
    return _plain_text_stylesheet(
        text_primary(), font_size=16, font_weight="bold", padding="8px 0"
    )


def caption_label_stylesheet() -> str:
    return _plain_text_stylesheet(text_primary(), padding="0 8px")


def log_empty_state_label_stylesheet() -> str:
    """MQTT 日志区空状态文案（浅色/深色均用 muted，避免抢正文视觉）。"""
    return _plain_text_stylesheet(text_muted(), padding="0 8px")


def page_empty_state_caption_stylesheet() -> str:
    """右侧工作区 MQTT 默认空状态说明文案。"""
    return _qlabel_stylesheet(text_primary(), font_size=14, font_weight="500")


def page_empty_state_fallback_stylesheet() -> str:
    """空状态图标缺失时的占位文字。"""
    return _qlabel_stylesheet(text_muted(), font_size=16)


def section_title_stylesheet() -> str:
    """页面内区块标题（如更新日志）。"""
    return _plain_text_stylesheet(
        text_primary(), font_size=18, font_weight="bold"
    )


def simple_table_stylesheet() -> str:
    """只读指标/摘要表（页面性能报告等轻量表格，非测点大表）。"""
    from utils.theme_palette import (
        divider_color,
        surface_elevated,
        surface_primary,
        text_primary,
    )

    return f"""
        QTableWidget {{
            background-color: {surface_elevated()};
            color: {text_primary()};
            gridline-color: {divider_color()};
            border: 1px solid {divider_color()};
            border-radius: 8px;
            outline: none;
        }}
        QHeaderView::section {{
            background-color: {surface_primary()};
            color: {text_primary()};
            border: none;
            border-bottom: 1px solid {divider_color()};
            padding: 6px 8px;
            font-weight: 600;
        }}
        QTableWidget::item {{
            padding: 4px 8px;
        }}
        QTableWidget::item:selected {{
            background-color: transparent;
            color: {text_primary()};
        }}
    """


def result_pass_stylesheet() -> str:
    """整体通过状态文案。"""
    return (
        f"background: transparent; color: {success_text_color()}; "
        f"font-size: 14px; font-weight: 600;"
    )


def result_fail_stylesheet() -> str:
    """整体未通过状态文案。"""
    return (
        f"background: transparent; color: {danger_text_color()}; "
        f"font-size: 14px; font-weight: 600;"
    )


def embedded_scroll_area_stylesheet() -> str:
    """内嵌滚动区：透明底板 + 主题化细滚动条。"""
    handle = "rgba(255, 255, 255, 0.22)" if is_app_dark() else "rgba(0, 0, 0, 0.18)"
    handle_hover = "rgba(13, 148, 136, 0.55)" if is_app_dark() else "rgba(13, 148, 136, 0.45)"
    return f"""
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QScrollArea > QWidget > QWidget {{
            background: transparent;
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 6px;
            margin: 2px 0;
        }}
        QScrollBar::handle:vertical {{
            background: {handle};
            border-radius: 3px;
            min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {handle_hover};
        }}
        QScrollBar::add-line:vertical,
        QScrollBar::sub-line:vertical {{
            height: 0;
            background: transparent;
        }}
        QScrollBar::add-page:vertical,
        QScrollBar::sub-page:vertical {{
            background: transparent;
        }}
    """


def markdown_reader_stylesheet() -> str:
    """只读 Markdown 文本区（更新日志等）。"""
    return f"""
        QTextEdit {{
            color: {text_primary()};
            font-size: 14px;
            line-height: 1.5;
            background: transparent;
            border: none;
            padding: 0;
        }}
        QTextEdit::placeholder {{
            color: {text_muted()};
        }}
    """


def loading_overlay_label_stylesheet() -> str:
    """表格加载遮罩说明文字。"""
    text_color_val = "rgba(255, 255, 255, 0.8)" if is_app_dark() else text_secondary()
    return _plain_text_stylesheet(text_color_val)


def compact_field_stylesheet() -> str:
    return f"""
        QLineEdit {{
            background-color: {edit_field_bg()};
            color: {text_primary()};
            border: 1px solid {edit_field_border()};
            border-radius: 6px;
            padding: 0 8px;
            font-size: 12px;
        }}
        QLineEdit:hover {{
            border-color: {edit_field_border_hover()};
        }}
        QLineEdit:focus {{
            border-color: #0D9488;
            outline: none;
        }}
    """



def _outlined_button_stylesheet(
    *,
    bg: str,
    text: str,
    border: str,
    radius_px: int,
    padding: str,
    font_px: int,
    hover_bg: str,
    hover_border: str | None = None,
    pressed_bg: str | None = None,
    disabled_text: str | None = None,
    disabled_bg: str | None = None,
    disabled_border: str | None = None,
) -> str:
    hover_border_rule = f"border-color: {hover_border};" if hover_border is not None else ""
    pressed_rule = (
        f"""
        QPushButton:pressed {{
            background-color: {pressed_bg};
        }}"""
        if pressed_bg is not None
        else ""
    )
    disabled_rule = (
        f"""
        QPushButton:disabled {{
            color: {disabled_text};
            background-color: {disabled_bg};
            border-color: {disabled_border};
        }}"""
        if disabled_text is not None and disabled_bg is not None and disabled_border is not None
        else ""
    )
    return f"""
        QPushButton {{
            background-color: {bg};
            color: {text};
            border: 1px solid {border};
            border-radius: {radius_px}px;
            padding: {padding};
            font-size: {font_px}px;
        }}
        QPushButton:hover {{
            background-color: {hover_bg};
            {hover_border_rule}
        }}{pressed_rule}{disabled_rule}
    """

def compact_button_stylesheet() -> str:
    return _outlined_button_stylesheet(
        bg=edit_field_bg(),
        text=text_primary(),
        border=edit_field_border(),
        radius_px=6,
        padding="0 16px",
        font_px=12,
        hover_bg="#3a3a3a" if is_app_dark() else "#f0f0f0",
        hover_border="#505050" if is_app_dark() else "#bfbfbf",
        pressed_bg="#1a1a1a" if is_app_dark() else "#e8e8e8",
    )

def ghost_link_button_stylesheet() -> str:
    hover = text_secondary()
    disabled = text_muted()
    return f"""
        QPushButton {{
            background: transparent;
            color: {text_primary()};
            border: none;
            padding: 4px 8px;
            font-size: 12px;
            min-height: 20px;
        }}
        QPushButton:hover {{
            color: {hover};
        }}
        QPushButton:disabled {{
            color: {disabled};
        }}
    """


def table_action_link_stylesheet() -> str:
    """表格操作列：查看/编辑等幽灵按钮。"""
    return f"""
        QPushButton {{
            background: transparent;
            color: {text_secondary()};
            border: none;
            border-radius: 4px;
            padding: 4px 12px;
            font-size: 12px;
            font-family: 'Segoe UI', Arial, sans-serif;
            min-height: 24px;
        }}
        QPushButton:hover {{
            background: {subtle_hover_bg()};
            color: {text_primary()};
        }}
        QPushButton:pressed {{
            background: {subtle_pressed_bg()};
        }}
    """


def table_action_primary_stylesheet() -> str:
    return _table_action_compact_stylesheet(
        bg="#0D9488" if is_app_dark() else "#0D9488",
        hover="#14B8A6" if is_app_dark() else "#14B8A6",
        pressed="#0F766E" if is_app_dark() else "#0F766E",
        disabled="rgba(255, 255, 255, 0.12)" if is_app_dark() else "#d9d9d9",
    )


def table_action_danger_stylesheet() -> str:
    dark = is_app_dark()
    return _table_action_compact_stylesheet(
        bg=color("destructive", dark=dark),
        hover="#F87171" if dark else "#EF4444",
        pressed="#B91C1C",
        disabled="rgba(255, 255, 255, 0.12)" if dark else color("muted", dark=False),
    )


def table_action_neutral_stylesheet() -> str:
    if is_app_dark():
        return _table_action_compact_stylesheet(
            bg=surface_chip(),
            hover=surface_chip_hover(),
            pressed="rgba(0, 0, 0, 0.34)",
            disabled="transparent",
            bordered=True,
            text_color=text_primary(),
            disabled_text=text_muted(),
        )
    muted = color("muted", dark=False)
    return _table_action_compact_stylesheet(
        bg=muted,
        hover="#6B7674",
        pressed="#4A5553",
        disabled="#A8B0AE",
    )


def _table_action_compact_stylesheet(
    *,
    bg: str,
    hover: str,
    pressed: str,
    disabled: str,
    bordered: bool = False,
    text_color: str | None = None,
    disabled_text: str | None = None,
) -> str:
    """表格行内编辑操作按钮：小字号、完整圆角与内边距。"""
    text_color_val = text_color or on_accent_text()
    dis_color = disabled_text or on_accent_text()
    border = f"1px solid {chip_border()};" if bordered else "border: none;"
    dis_bg = disabled
    return f"""
        QPushButton {{
            background-color: {bg};
            color: {text_color_val};
            {border}
            border-radius: 6px;
            padding: 2px 8px;
            font-size: 10px;
            font-family: 'Segoe UI', Arial, sans-serif;
            font-weight: 600;
            min-height: 20px;
            max-height: 24px;
        }}
        QPushButton:hover {{
            background-color: {hover};
        }}
        QPushButton:pressed {{
            background-color: {pressed};
        }}
        QPushButton:disabled {{
            background-color: {dis_bg};
            color: {dis_color};
        }}
    """


def pagination_button_stylesheet() -> str:
    return _outlined_button_stylesheet(
        bg=surface_chip(),
        text=text_primary(),
        border=chip_border(),
        radius_px=6,
        padding="4px 10px",
        font_px=12,
        hover_bg=surface_chip_hover(),
        hover_border=chip_border_hover(),
        disabled_text=text_muted(),
        disabled_bg="transparent",
        disabled_border=chip_border(),
    )

def edit_lineedit_stylesheet() -> str:
    return f"""
        QLineEdit {{
            background: {edit_field_bg()};
            color: {text_primary()};
            border: 1px solid {edit_field_border()};
            border-radius: 8px;
            padding: 5px 8px;
            font-size: 14px;
            font-family: 'Segoe UI', Arial, sans-serif;
            outline: none;
        }}
        QLineEdit:hover {{
            background: {edit_field_bg_hover()};
            border-color: {edit_field_border_hover()};
        }}
        QLineEdit:focus {{
            background: {edit_field_bg_hover()};
            border: none;
            background: {color('focus-ring-bg', dark=is_app_dark())};
            outline: none;
        }}
    """


def edit_combobox_stylesheet(arrow_path: str) -> str:
    # QSS url() 必须使用正斜杠；Windows 反斜杠会被当作转义导致解析失败
    arrow_url = (arrow_path or "").replace("\\", "/")
    popup_bg = edit_popup_bg()
    popup_border = edit_popup_border()
    item_hover = edit_popup_item_hover_bg()
    item_selected = edit_popup_item_selected_bg()
    return f"""
        QComboBox {{
            background: {edit_field_bg()};
            color: {text_primary()};
            border: 1px solid {edit_field_border()};
            border-radius: 8px;
            padding: 4px 6px;
            font-size: 14px;
            font-family: 'Segoe UI', Arial, sans-serif;
        }}
        QComboBox:hover {{
            background: {edit_field_bg_hover()};
            border-color: {edit_field_border_hover()};
        }}
        QComboBox:focus {{
            background: {edit_field_bg_hover()};
            border: none;
            background: {color('focus-ring-bg', dark=is_app_dark())};
            outline: none;
        }}
        QComboBox::separator {{
            width: 0px;
            background: transparent;
        }}
        QComboBox::drop-down {{
            border: none;
            background: transparent;
        }}
        QComboBox::down-arrow {{
            image: url("{arrow_url}");
            width: 16px;
            height: 16px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {popup_bg};
            color: {text_primary()};
            border: 1px solid {popup_border};
            border-radius: 8px;
            padding: 4px;
            outline: none;
            selection-background-color: {item_selected};
            selection-color: {text_primary()};
            font-family: 'Segoe UI', Arial, sans-serif;
        }}
        QComboBox QAbstractItemView::item {{
            min-height: 24px;
            padding: 4px 8px;
            border-radius: 4px;
            color: {text_primary()};
        }}
        QComboBox QAbstractItemView::item:hover {{
            background-color: {item_hover};
        }}
        QComboBox QAbstractItemView::item:selected {{
            background-color: {item_selected};
            color: {text_primary()};
        }}
    """


def edit_textedit_stylesheet() -> str:
    return f"""
        QTextEdit {{
            background: {edit_field_bg()};
            color: {text_primary()};
            border: 1px solid {edit_field_border()};
            border-radius: 8px;
            padding: 4px 6px;
            font-size: 14px;
            font-family: 'Segoe UI', Arial, sans-serif;
            min-height: 60px;
        }}
        QTextEdit:hover {{
            background: {edit_field_bg_hover()};
            border-color: {edit_field_border_hover()};
        }}
        QTextEdit:focus {{
            background: {edit_field_bg_hover()};
            border: none;
            background: {color('focus-ring-bg', dark=is_app_dark())};
            outline: none;
        }}
    """


def device_toolbar_icon_stylesheet(*, active: bool = False) -> str:
    """设备工具栏「自定义 MQTT 报文」纸飞机按钮。"""
    size = 32
    radius = 8
    focus_ring = "outline: none; border: none;"

    if active:
        if is_app_dark():
            bg, hover, pressed = (
                "rgba(13, 148, 136, 0.22)",
                "rgba(13, 148, 136, 0.35)",
                "rgba(13, 148, 136, 0.42)",
            )
        else:
            bg, hover, pressed = (
                "rgba(13, 148, 136, 0.14)",
                "rgba(13, 148, 136, 0.22)",
                "rgba(13, 148, 136, 0.30)",
            )
        return f"""
            QPushButton {{
                background: {bg};
                border: none;
                border-radius: {radius}px;
                min-width: {size}px;
                min-height: {size}px;
                max-width: {size}px;
                max-height: {size}px;
                padding: 0;
                outline: none;
            }}
            QPushButton:hover {{
                background: {hover};
            }}
            QPushButton:pressed {{
                background: {pressed};
            }}
            QPushButton:focus {{
                outline: none;
                border: none;
            }}
            QPushButton:focus-visible {{
                {focus_ring}
                background: {hover};
            }}
        """

    bg = surface_chip()
    hover = surface_chip_hover()
    return f"""
        QPushButton {{
            background: {bg};
            border: none;
            border-radius: {radius}px;
            min-width: {size}px;
            min-height: {size}px;
            max-width: {size}px;
            max-height: {size}px;
            padding: 0;
            outline: none;
        }}
        QPushButton:hover {{
            background: {hover};
        }}
        QPushButton:pressed {{
            background: {subtle_pressed_bg()};
        }}
        QPushButton:focus {{
            outline: none;
            border: none;
            background: {hover};
        }}
        QPushButton:focus-visible {{
            {focus_ring}
        }}
    """


def device_toolbar_menu_stylesheet() -> str:
    return f"""
        QPushButton {{
            background: {surface_chip()};
            border: none;
            border-radius: {radius('pill')}px;
            color: {text_primary()};
            font-size: 24px;
            font-weight: bold;
            min-width: 32px;
            min-height: 32px;
            max-width: 32px;
            max-height: 32px;
        }}
        QPushButton:hover {{
            background: {surface_chip_hover()};
            border-color: {chip_border_hover()};
        }}
        QPushButton:focus {{
            outline: none;
            border: none;
            background: {surface_chip_hover()};
        }}
        QPushButton:focus-visible {{
            outline: none;
            border: none;
            background: {surface_chip_hover()};
        }}
    """


def _compact_plus_button_stylesheet(*, size: int, radius: int, font_px: int) -> str:
    """设备栏/页签栏共用的「+」按钮样式（与 surface_chip 工具栏按钮一致）。"""
    return f"""
        QPushButton {{
            background: {surface_chip()};
            border: none;
            border-radius: {radius}px;
            color: {text_primary()};
            font-size: {font_px}px;
            font-weight: 500;
            min-width: {size}px;
            min-height: {size}px;
            max-width: {size}px;
            max-height: {size}px;
            padding: 0;
            outline: none;
        }}
        QPushButton:hover {{
            background: {surface_chip_hover()};
            color: {text_primary()};
        }}
        QPushButton:pressed {{
            background: {subtle_pressed_bg()};
        }}
        QPushButton:focus {{
            outline: none;
            border: none;
            background: {surface_chip_hover()};
        }}
        QPushButton:focus-visible {{
            outline: none;
            border: none;
            background: {surface_chip_hover()};
        }}
        QPushButton:disabled {{
            color: {text_muted()};
            background: {surface_chip()};
        }}
    """


def device_toolbar_add_stylesheet() -> str:
    return _compact_plus_button_stylesheet(size=32, radius=8, font_px=18)


def tab_add_button_stylesheet() -> str:
    return _compact_plus_button_stylesheet(size=28, radius=6, font_px=16)


def tab_close_button_stylesheet() -> str:
    """页签栏关闭按钮：圆形背景（与 20×20 固定尺寸对齐）。"""
    if is_app_dark():
        fg = "rgba(255, 255, 255, 0.65)"
        fg_hover = "#ffffff"
        hover_bg = "rgba(255, 255, 255, 0.12)"
        focus_bg = "rgba(255, 255, 255, 0.08)"
        pressed_bg = "rgba(255, 255, 255, 0.18)"
    else:
        fg = "rgba(100, 100, 100, 0.55)"
        fg_hover = "#505050"
        hover_bg = "rgba(0, 0, 0, 0.06)"
        focus_bg = "rgba(0, 0, 0, 0.04)"
        pressed_bg = "rgba(0, 0, 0, 0.10)"
    return f"""
        QPushButton {{
            background: transparent;
            border: none;
            border-radius: 10px;
            font-size: 16px;
            color: {fg};
            text-align: center;
            padding: 0;
            margin: 0;
            outline: none;
        }}
        QPushButton:hover {{
            background: {hover_bg};
            color: {fg_hover};
        }}
        QPushButton:pressed {{
            background: {pressed_bg};
            color: {fg_hover};
        }}
        QPushButton:focus {{
            outline: none;
            background: transparent;
            color: {fg};
        }}
        QPushButton:focus-visible {{
            outline: none;
            background: {focus_bg};
            color: {fg_hover};
        }}
        QPushButton:pressed:focus-visible {{
            background: {pressed_bg};
            color: {fg_hover};
        }}
    """


# ============================================================
# 语义化颜色常量（Phase 2: 架构优化）
# ============================================================

def text_primary_color() -> str:
    """主要文本颜色（委托 theme_palette，与 token 一致）。"""
    return text_primary()


def text_secondary_color() -> str:
    """次要文本颜色。"""
    return text_secondary()


def text_muted_color() -> str:
    """弱化文本颜色（提示、占位符等）。"""
    return text_muted()


def danger_text_color() -> str:
    """危险/错误提示文字（destructive token）。"""
    return color("destructive", dark=is_app_dark())


def success_text_color() -> str:
    """成功提示文字（使用主题 Teal 主色）"""
    return color("primary", dark=is_app_dark())


def warning_text_color() -> str:
    """警告提示文字"""
    return "#ffa94d"


def hint_text_style() -> str:
    """提示文本样式（用于标签旁的说明文字）"""
    text_color_val = text_muted_color()
    return f"background: transparent; color: {text_color_val}; font-size: 12px;"


def error_hint_style() -> str:
    """错误提示样式（用于验证失败提示）"""
    return f"background: transparent; color: {danger_text_color()}; font-size: 12px;"


def success_hint_style() -> str:
    """成功提示样式（用于验证通过提示）"""
    return f"background: transparent; color: {success_text_color()}; font-size: 12px;"


def required_mark_html(body: str) -> str:
    """生成必填标记HTML（使用主题色）"""
    return f"<span style='color: {danger_text_color()};'>*</span> {body}"


# ============================================================
# 日志高亮专用函数（Phase B: 日志高亮优化）
# ============================================================

def log_highlight_style(text: str) -> str:
    """日志搜索关键词高亮HTML（自适应深浅色主题）

    深色模式：柔和金色半透明背景 + 白字
    浅色模式：浅黄背景 + 黑字
    """
    if is_app_dark():
        bg = "rgba(255, 215, 0, 0.35)"
        text_color = "#ffffff"
    else:
        bg = "rgba(255, 235, 59, 0.5)"
        text_color = "#000000"
    return f"<span style='background-color: {bg}; color: {text_color};'>{text}</span>"


def mqtt_custom_send_button_stylesheet() -> str:
    """自定义 MQTT 报文面板「发送」按钮。"""
    if is_app_dark():
        bg, hover, pressed = "#0D9488", "#14B8A6", "#0F766E"
        disabled_bg = "rgba(0, 0, 0, 0.24)"
    else:
        bg, hover, pressed = "#0F766E", "#0D9488", "#0F766E"
        disabled_bg = "#d9d9d9"
    return f"""
        QPushButton {{
            background-color: {bg};
            color: {on_accent_text()};
            border: none;
            border-radius: 8px;
            padding: 8px 18px;
            font-size: 14px;
            font-weight: 600;
            outline: none;
        }}
        QPushButton:hover {{
            background-color: {hover};
        }}
        QPushButton:pressed {{
            background-color: {pressed};
        }}
        QPushButton:focus {{
            outline: none;
        }}
        QPushButton:focus-visible {{
            outline: none;
            border: 2px solid rgba(13, 148, 136, 0.55);
        }}
        QPushButton:disabled {{
            background-color: {disabled_bg};
            color: {text_muted()};
        }}
    """


def device_list_menu_stylesheet() -> str:
    """设备卡片三点菜单 / CommonMenu 统一样式（见 floating_menu_style）。"""
    from components.common.floating_menu_style import floating_menu_qmenu_stylesheet

    return floating_menu_qmenu_stylesheet()


def main_window_chrome_stylesheet(*, maximized: bool = False) -> str:
    """主窗口壳层 QSS；最大化/全屏时使用直角。"""
    from utils.style_manager import global_style_manager

    base = global_style_manager.get_style("window", "main_window")
    radius = "0px" if maximized else "10px"
    if re.search(r"border-radius\s*:", base):
        return re.sub(r"border-radius\s*:\s*[^;]+;", f"border-radius: {radius};", base)
    return f"{base.rstrip()}; border-radius: {radius};"


def status_bar_container_stylesheet() -> str:
    from utils.design_tokens import color

    if is_app_dark():
        return """QWidget#MqttStatusBar {
        background: rgba(255, 255, 255, 0.05);
        border: none;
        border-top: 1px solid rgba(255, 255, 255, 0.06);
        border-bottom-left-radius: 4px;
        border-bottom-right-radius: 4px;
    }"""
    elevated = color("surface-elevated", dark=False)
    border = color("border-subtle", dark=False)
    return f"""QWidget#MqttStatusBar {{
        background: {elevated};
        border: none;
        border-top: 1px solid {border};
        border-bottom-left-radius: 4px;
        border-bottom-right-radius: 4px;
    }}"""


def status_bar_primary_label_stylesheet() -> str:
    from utils.qt_scale import scaled

    text_color_val = "#ffffff" if is_app_dark() else "#1a1a1a"
    fs = scaled(11)
    return f"""QLabel {{
        color: {text_color_val};
        font-size: {fs}px;
        font-weight: bold;
        font-family: "PingFang SC", "Helvetica Neue", sans-serif;
    }}"""


def status_bar_secondary_label_stylesheet() -> str:
    from utils.qt_scale import scaled

    text_color_val = text_secondary() if is_app_dark() else "#525252"
    fs = scaled(10)
    return f"""QLabel {{
        color: {text_color_val};
        font-size: {fs}px;
        font-weight: normal;
        font-family: "PingFang SC", "Helvetica Neue", sans-serif;
    }}"""


def status_bar_muted_label_stylesheet() -> str:
    from utils.qt_scale import scaled

    text_color_val = text_muted() if is_app_dark() else "#555555"
    fs = scaled(10)
    return f"""QLabel {{
        color: {text_color_val};
        font-size: {fs}px;
        font-family: "PingFang SC", "Helvetica Neue", sans-serif;
    }}"""


def status_bar_separator_stylesheet() -> str:
    text_color_val = text_muted() if is_app_dark() else "#b0b0b0"
    return f"color: {text_color_val}; font-size: 10px;"


def status_bar_memory_level_color(percent: float) -> str:
    """状态栏内存占比着色（深/浅主题均可读）。"""
    if percent > 80:
        return "#ff6b6b" if is_app_dark() else "#dc2626"
    if percent > 60:
        return "#ffa94d" if is_app_dark() else "#b45309"
    return "#e0e0e0" if is_app_dark() else "#525252"


def status_bar_thread_level_color(load_ratio: float) -> str:
    """状态栏线程池负载着色（深/浅主题均可读）。"""
    if load_ratio > 0.8:
        return "#ffa94d" if is_app_dark() else "#b45309"
    return "#999999" if is_app_dark() else "#525252"


def status_bar_metric_label_stylesheet(text_color_val: str) -> str:
    return f"""QLabel {{
        color: {text_color_val};
        font-size: 10px;
        font-weight: normal;
        font-family: "PingFang SC", "Microsoft YaHei UI", sans-serif;
    }}"""


def xtools_workspace_brand_html(suffix: str) -> str:
    """左栏顶栏 X.tools / X.mqtt 品牌字。"""
    dark = is_app_dark()
    brand = text_primary()
    suffix_color = text_secondary() if dark else color("muted", dark=False)
    return (
        f'<span style="font-size: 18px; font-weight: bold; color: {brand};">X</span>'
        f'<span style="font-size: 14px; font-weight: bold; color: {suffix_color};">'
        f".{suffix}</span>"
    )


def xtools_brand_chip_stylesheet() -> str:
    if is_app_dark():
        return """
            QLabel {
                background: rgba(255, 255, 255, 0.2);
                border: 1px solid rgba(0, 255, 255, 0.05);
                border-radius: 4px;
                padding: 0;
                text-align: center;
                qproperty-alignment: AlignCenter;
            }
        """
    return f"""
        QLabel {{
            background: {surface_chip()};
            border: 1px solid {chip_border()};
            border-radius: 4px;
            padding: 0;
            text-align: center;
            qproperty-alignment: AlignCenter;
        }}
    """


def collapsed_tab_pill_stylesheet() -> str:
    """右侧收起态顶栏页签胶囊：复用页签栏 active 面色 + label_active 字色。"""
    dark = is_app_dark()
    # 与 utils/styles/tab.py / light_patches 中 tab.active / label_active 对齐
    bg = color("surface-elevated", dark=True) if dark else color("surface-inset", dark=False)
    fg = color("primary", dark=dark)
    hover = state_layer_hover(dark=dark)
    r = radius("sm")
    return f"""
        QPushButton#CollapsedTabPill {{
            background: {bg};
            border: none;
            border-radius: {r}px;
            padding: 0px;
            color: {fg};
            text-align: left;
        }}
        QPushButton#CollapsedTabPill:hover {{
            background: {hover};
        }}
        QPushButton#CollapsedTabPill:pressed {{
            background: {hover};
        }}
        QPushButton#CollapsedTabPill QLabel {{
            background: transparent;
            border: none;
            color: {fg};
            font-size: 14px;
            font-weight: 600;
            font-family: {font_stack('ui')};
        }}
    """


def collapsed_tab_switch_menu_stylesheet() -> str:
    """收起态页签切换下拉：复用设备卡片三点菜单底板，行内容自绘。"""
    from components.common.floating_menu_style import floating_menu_qmenu_stylesheet

    return floating_menu_qmenu_stylesheet()


def publish_mode_auto_stylesheet() -> str:
    text_color_val = "#0D9488" if is_app_dark() else "#0F766E"
    return _plain_text_stylesheet(text_color_val, font_weight="bold", margin="0 10px")


def publish_mode_manual_stylesheet() -> str:
    text_color_val = "#5b9bd5" if is_app_dark() else "#1256a0"
    return _plain_text_stylesheet(text_color_val, font_weight="bold", margin="0 10px")
