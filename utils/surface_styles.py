"""扁平商业化 surface QSS 构建器（替代 glass_panel_stylesheet 默认用法）。"""

from __future__ import annotations

from utils.design_tokens import (
    border_none,
    color,
    font_stack,
    input_border_default,
    input_border_focus,
    primary_rgba,
    radius,
)


def _resolve_dark(dark: bool | None) -> bool:
    if dark is not None:
        return dark
    from utils.theme_palette import is_app_dark

    return is_app_dark()


def combo_down_arrow_path(*, dark: bool | None = None) -> str:
    """下拉箭头图标：深色主题用白箭头，浅色主题用深色箭头。"""
    from utils.path_manager import global_path_manager

    name = "down_arrow.svg" if _resolve_dark(dark) else "down_arrow_dark.svg"
    return global_path_manager.get_icon_path(name).replace("\\", "/")


def flat_panel_stylesheet(
    *,
    radius_px: int | None = None,
    elevated: bool = False,
    extra: str = "",
    dark: bool | None = None,
) -> str:
    """实色面板：仅 background + radius，默认无边框。"""
    resolved = _resolve_dark(dark)
    r = radius_px if radius_px is not None else radius("md")
    bg_key = "surface-elevated" if elevated else "surface"
    bg = color(bg_key, dark=resolved)
    extra_block = f"\n{extra.strip()}" if extra else ""
    return f"""background: {bg};
border-radius: {r}px;
{border_none()}{extra_block}"""


def flat_frame_stylesheet(
    *,
    object_name: str,
    radius_px: int | None = None,
    elevated: bool = False,
    dark: bool | None = None,
) -> str:
    panel = flat_panel_stylesheet(radius_px=radius_px, elevated=elevated, dark=dark)
    indented = panel.replace("\n", "\n    ")
    return f"QFrame#{object_name} {{\n    {indented}\n}}"


def flat_input_stylesheet(
    *,
    radius_px: int | None = None,
    dark: bool | None = None,
    inset: bool = False,
) -> str:
    """表单输入：默认无边框，聚焦用背景 + 极淡 ring。"""
    resolved = _resolve_dark(dark)
    r = radius_px if radius_px is not None else radius("sm")
    if inset and not resolved:
        bg = color("surface-inset", dark=False)
        bg_hover = color("input-inset-hover", dark=False)
        bg_focus = color("input-inset-focus", dark=False)
    else:
        bg = color("input-bg", dark=resolved)
        bg_hover = color("input-bg-hover", dark=resolved)
        bg_focus = color("input-bg-focus", dark=resolved)
    fg = color("foreground", dark=resolved)
    placeholder = color("muted", dark=resolved)
    sel_bg = color("selection-bg", dark=resolved)
    on_primary = color("on-primary", dark=resolved)
    focus_bg = color("focus-ring-bg", dark=resolved)
    return f"""QLineEdit, QTextEdit {{
    background-color: {bg};
    color: {fg};
    border: {input_border_default(dark=resolved)};
    border-radius: {r}px;
    padding: 8px 10px;
    font-size: 14px;
    font-family: {font_stack("ui")};
    selection-background-color: {sel_bg};
    selection-color: {on_primary if resolved else fg};
}}
QLineEdit:hover, QTextEdit:hover {{
    background-color: {bg_hover};
}}
QLineEdit:focus, QTextEdit:focus {{
    border: {input_border_focus(dark=resolved)};
    background-color: {focus_bg if resolved else bg_focus};
}}
QLineEdit::placeholder, QTextEdit::placeholder {{
    color: {placeholder};
}}"""


def flat_line_edit_stylesheet(*, radius_px: int | None = None, dark: bool | None = None) -> str:
    """单行输入（发布控制等，较小字号）。"""
    resolved = _resolve_dark(dark)
    r = radius_px if radius_px is not None else radius("sm")
    bg = color("input-bg", dark=resolved)
    bg_hover = color("input-bg-hover", dark=resolved)
    fg = color("foreground", dark=resolved)
    placeholder = color("muted", dark=resolved)
    sel_bg = color("selection-bg", dark=resolved)
    focus_bg = color("focus-ring-bg", dark=resolved)
    border = input_border_default(dark=resolved)
    return f"""QLineEdit {{
    background-color: {bg};
    color: {fg};
    border: {border};
    border-radius: {r}px;
    padding: 5px;
    font-size: 12px;
    selection-background-color: {sel_bg};
}}
QLineEdit:hover {{
    background-color: {bg_hover};
}}
QLineEdit:focus {{
    border: {input_border_focus(dark=resolved)};
    background-color: {focus_bg if resolved else color('input-bg-focus', dark=resolved)};
}}
QLineEdit::placeholder {{
    color: {placeholder};
}}"""


def flat_combo_stylesheet(
    *,
    down_arrow_path: str,
    radius_px: int | None = None,
    dark: bool | None = None,
    font_size: int = 14,
    min_height: int = 20,
    padding: str = "6px 32px 6px 10px",
    drop_down_width: int = 28,
    inset: bool = False,
) -> str:
    """下拉框：默认无边框，聚焦时再出现极淡描边。"""
    down_arrow_path = down_arrow_path.replace("\\", "/")
    resolved = _resolve_dark(dark)
    r = radius_px if radius_px is not None else radius("sm")

    # 浅色主题强制深色箭头；若调用方已传入 dark 版路径则保持
    if not resolved and "down_arrow_dark.svg" not in down_arrow_path:
        down_arrow_path = combo_down_arrow_path(dark=False)
    
    if inset and not resolved:
        bg = color("surface-inset", dark=False)
        bg_hover = color("input-inset-hover", dark=False)
        bg_focus = color("input-inset-focus", dark=False)
    else:
        bg = color("input-bg", dark=resolved)
        bg_hover = color("input-bg-hover", dark=resolved)
        bg_focus = color("input-bg-focus", dark=resolved)
    popup_bg = color("surface-elevated", dark=resolved)
    fg = color("foreground", dark=resolved)
    item_sel = primary_rgba(0.18 if resolved else 0.14, dark=resolved)
    focus_bg = color("focus-ring-bg", dark=resolved)
    border = input_border_default(dark=resolved)
    popup_border = "none"
    drop_down_divider = (
        f"border-left: 1px solid {color('border-subtle', dark=False)};"
        if inset and not resolved
        else "border: none;"
    )
    return f"""QComboBox {{
    background-color: {bg};
    color: {fg};
    border: {border};
    border-radius: {r}px;
    padding: {padding};
    font-size: {font_size}px;
    min-height: {min_height}px;
    font-family: {font_stack("ui")};
}}
QComboBox:hover {{
    background-color: {bg_hover};
}}
QComboBox:focus {{
    border: {input_border_focus(dark=resolved)};
    background-color: {focus_bg if resolved else bg_focus};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    {drop_down_divider}
    width: {drop_down_width}px;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url({down_arrow_path});
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background-color: {popup_bg};
    color: {fg};
    border: {popup_border};
    border-radius: {r}px;
    padding: 4px;
    selection-background-color: {item_sel};
    selection-color: {fg};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    padding: 6px 10px;
    min-height: 22px;
    border-radius: 4px;
    color: {fg};
}}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{
    background-color: {item_sel};
    color: {fg};
}}"""


def _log_toolbar_inset_shell(*, dark: bool) -> dict[str, str]:
    """日志工具栏 inset 胶囊壳 token（深/浅同结构：底 + 1px 边框 + hover）。"""
    if dark:
        return {
            "bg": "rgba(0, 0, 0, 0.28)",
            "bg_hover": "rgba(0, 0, 0, 0.34)",
            "bg_pressed": "rgba(0, 0, 0, 0.40)",
            "border": "1px solid rgba(255, 255, 255, 0.14)",
            "border_top": "1px solid rgba(255, 255, 255, 0.18)",
            "border_hover": "rgba(255, 255, 255, 0.22)",
            "fg": "rgba(255, 255, 255, 0.88)",
            "fg_muted": "rgba(255, 255, 255, 0.58)",
            "fg_icon": "rgba(255, 255, 255, 0.75)",
            "fg_icon_hover": "rgba(255, 255, 255, 0.95)",
            "placeholder": "rgba(255, 255, 255, 0.38)",
            "focus_border": "rgba(13, 148, 136, 0.5)",
            "badge_bg": "rgba(255, 255, 255, 0.05)",
            "badge_border": "1px solid rgba(255, 255, 255, 0.08)",
        }
    border = color("border-subtle", dark=False)
    inset = color("surface-inset", dark=False)
    inset_hover = color("input-inset-hover", dark=False)
    return {
        "bg": inset,
        "bg_hover": inset_hover,
        "bg_pressed": color("input-inset-hover", dark=False),
        "border": f"1px solid {border}",
        "border_top": f"1px solid {border}",
        "border_hover": border,
        "fg": color("foreground", dark=False),
        "fg_muted": color("muted", dark=False),
        "fg_icon": color("foreground", dark=False),
        "fg_icon_hover": color("primary-hover", dark=False),
        "placeholder": color("muted", dark=False),
        "focus_border": primary_rgba(0.45, dark=False),
        "badge_bg": inset,
        "badge_border": f"1px solid {border}",
    }


def mqtt_log_toolbar_combo_stylesheet(*, down_arrow_path: str, dark: bool = False) -> str:
    """MQTT 日志工具栏下拉：与 mqtt_page 深色结构一致的 inset 胶囊。"""
    down_arrow_path = down_arrow_path.replace("\\", "/")
    if not dark and "down_arrow_dark.svg" not in down_arrow_path:
        down_arrow_path = combo_down_arrow_path(dark=False)
    shell = _log_toolbar_inset_shell(dark=dark)
    popup_bg = color("surface-elevated", dark=dark)
    item_sel = primary_rgba(0.18 if dark else 0.14, dark=dark)
    popup_border = (
        "1px solid rgba(255, 255, 255, 0.14)"
        if dark
        else f"1px solid {color('border-subtle', dark=False)}"
    )
    return f"""QComboBox#MqttLogToolbarCombo {{
    background-color: {shell["bg"]};
    color: {shell["fg"]};
    border: {shell["border"]};
    border-top: {shell["border_top"]};
    border-radius: 12px;
    padding: 1px 22px 1px 12px;
    font-size: 12px;
    height: 24px;
    min-height: 24px;
    max-height: 24px;
    outline: none;
}}
QComboBox#MqttLogToolbarCombo:hover {{
    background-color: {shell["bg_hover"]};
    border-color: {shell["border_hover"]};
}}
QComboBox#MqttLogToolbarCombo::drop-down {{
    border: none;
    width: 22px;
    height: 22px;
    border-top-right-radius: 12px;
    border-bottom-right-radius: 12px;
    subcontrol-origin: padding;
    subcontrol-position: center right;
}}
QComboBox#MqttLogToolbarCombo::down-arrow {{
    image: url({down_arrow_path});
    width: 10px;
    height: 10px;
}}
QComboBox#MqttLogToolbarCombo:focus {{
    border-color: {shell["focus_border"]};
    outline: none;
}}
QComboBox#MqttLogToolbarCombo QAbstractItemView {{
    background-color: {popup_bg if not dark else "rgba(0, 0, 0, 0.32)"};
    color: {shell["fg"] if not dark else "rgba(255, 255, 255, 0.9)"};
    border: {popup_border};
    border-radius: 12px;
    padding: 4px;
    font-size: 12px;
    outline: none;
}}
QComboBox#MqttLogToolbarCombo QAbstractItemView::item {{
    padding: 6px 10px;
    min-height: 22px;
    border-radius: 4px;
}}
QComboBox#MqttLogToolbarCombo QAbstractItemView::item:hover,
QComboBox#MqttLogToolbarCombo QAbstractItemView::item:selected {{
    background-color: {item_sel};
}}"""


def mqtt_log_count_badge_stylesheet(*, dark: bool = False) -> str:
    shell = _log_toolbar_inset_shell(dark=dark)
    return f"""QLabel#MqttLogCountBadge {{
    color: {shell["fg_muted"]};
    font-size: 12px;
    font-weight: 500;
    padding: 0 12px;
    min-height: 24px;
    max-height: 24px;
    background: {shell["badge_bg"]};
    border: {shell["badge_border"]};
    border-radius: 12px;
}}"""


def mqtt_log_search_line_stylesheet(*, dark: bool = False) -> str:
    shell = _log_toolbar_inset_shell(dark=dark)
    return f"""QLineEdit#MqttLogSearchLine {{
    background: {shell["bg"]};
    color: {shell["fg"] if not dark else "rgba(255, 255, 255, 0.92)"};
    border: {shell["border"]};
    border-top: {shell["border_top"]};
    border-radius: 12px;
    font-size: 12px;
    padding: 0 28px 0 30px;
    height: 24px;
    min-height: 24px;
    max-height: 24px;
    min-width: 160px;
    outline: none;
    text-align: left;
}}
QLineEdit#MqttLogSearchLine:hover {{
    border-color: {shell["border_hover"]};
}}
QLineEdit#MqttLogSearchLine:focus {{
    border-color: {shell["focus_border"]};
    outline: none;
}}
QLineEdit#MqttLogSearchLine::placeholder {{
    color: {shell["placeholder"]};
    text-align: left;
}}"""


def mqtt_log_icon_btn_stylesheet(*, dark: bool = False) -> str:
    shell = _log_toolbar_inset_shell(dark=dark)
    return f"""QPushButton#MqttLogIconBtn {{
    background-color: {shell["bg"]};
    color: {shell["fg_icon"]};
    border: {shell["border"]};
    border-top: {shell["border_top"]};
    border-radius: 12px;
    font-size: 12px;
    outline: none;
}}
QPushButton#MqttLogIconBtn:hover {{
    background-color: {shell["bg_hover"]};
    color: {shell["fg_icon_hover"]};
    border-color: {shell["border_hover"]};
}}
QPushButton#MqttLogIconBtn:pressed {{
    background-color: {shell["bg_pressed"]};
}}"""


def mqtt_log_clear_chip_stylesheet(*, dark: bool = False) -> str:
    if dark:
        return """QPushButton {
    background-color: rgba(90, 160, 255, 0.12);
    color: #c8dcff;
    border: 1px solid rgba(90, 160, 255, 0.38);
    border-radius: 12px;
    font-size: 11px;
    font-weight: bold;
    padding: 0;
    margin: 0;
    text-align: center;
    outline: none;
}
QPushButton:hover {
    background-color: rgba(90, 160, 255, 0.24);
    color: #f0f6ff;
    border-color: rgba(120, 185, 255, 0.72);
}
QPushButton:pressed {
    background-color: rgba(90, 160, 255, 0.34);
    color: #ffffff;
    border-color: rgba(150, 200, 255, 0.85);
}
QPushButton:focus {
    outline: none;
}"""
    primary = color("primary-hover", dark=False)
    return f"""QPushButton {{
    background-color: {primary_rgba(0.08, dark=False)};
    color: {primary};
    border: 1px solid {primary_rgba(0.38, dark=False)};
    border-radius: 12px;
    font-size: 11px;
    font-weight: bold;
    padding: 0;
    margin: 0;
    text-align: center;
    outline: none;
}}
QPushButton:hover {{
    background-color: {primary_rgba(0.14, dark=False)};
    color: {primary};
    border-color: {primary_rgba(0.55, dark=False)};
}}
QPushButton:pressed {{
    background-color: {primary_rgba(0.22, dark=False)};
    color: {primary};
    border-color: {primary_rgba(0.65, dark=False)};
}}
QPushButton:focus {{
    outline: none;
}}"""

