"""Glassmorphism surface tokens for QSS (deprecated — 请优先使用 surface_styles / design_tokens)。"""

from __future__ import annotations

from utils.theme_palette import is_app_dark
from utils.surface_styles import flat_input_stylesheet as _flat_input
from utils.surface_styles import flat_line_edit_stylesheet as _flat_line
from utils.surface_styles import flat_panel_stylesheet as _flat_panel


def _resolve_dark(dark: bool | None) -> bool:
    return is_app_dark() if dark is None else dark


def glass_canvas_background(*, dark: bool | None = None) -> str:
    from utils.design_tokens import color as token_color

    return token_color("background", dark=_resolve_dark(dark))


def glass_fill(*, strong: bool = False, dark: bool | None = None) -> str:
    if _resolve_dark(dark):
        return "rgba(255, 255, 255, 0.11)" if strong else "rgba(255, 255, 255, 0.07)"
    return "rgba(255, 255, 255, 0.78)" if strong else "rgba(255, 255, 255, 0.55)"


def glass_border(*, strong: bool = False, dark: bool | None = None) -> str:
    if _resolve_dark(dark):
        return "rgba(255, 255, 255, 0.18)" if strong else "rgba(255, 255, 255, 0.11)"
    return "rgba(255, 255, 255, 0.92)" if strong else "rgba(255, 255, 255, 0.62)"


def glass_border_outer(*, dark: bool | None = None) -> str:
    if _resolve_dark(dark):
        return "rgba(255, 255, 255, 0.06)"
    return "rgba(0, 0, 0, 0.07)"


def glass_highlight_border(*, dark: bool | None = None) -> str:
    if _resolve_dark(dark):
        return "rgba(255, 255, 255, 0.24)"
    return "rgba(255, 255, 255, 0.98)"


def glass_inset_background(*, dark: bool | None = None) -> str:
    """列表/输入区内凹层。"""
    if _resolve_dark(dark):
        return "rgba(0, 0, 0, 0.22)"
    return "#eef1f5"


def glass_panel_stylesheet(
    *,
    radius: int = 16,
    strong: bool = False,
    extra: str = "",
    dark: bool | None = None,
) -> str:
    """兼容旧 API：转发至 flat_panel_stylesheet。"""
    _ = strong
    return _flat_panel(radius_px=radius, elevated=False, extra=extra, dark=dark)


def glass_input_stylesheet(*, radius: int = 10, dark: bool | None = None) -> str:
    return _flat_input(radius_px=radius, dark=dark)


def glass_line_edit_stylesheet(*, radius: int = 8, dark: bool | None = None) -> str:
    return _flat_line(radius_px=radius, dark=dark)


def glass_frame_stylesheet(
    *,
    object_name: str,
    radius: int = 16,
    strong: bool = False,
    dark: bool | None = None,
) -> str:
    panel = glass_panel_stylesheet(radius=radius, strong=strong, dark=dark)
    indented = panel.replace("\n", "\n    ")
    return f"QFrame#{object_name} {{\n    {indented}\n}}"


def glass_form_fields_stylesheet(*, radius: int = 8, dark: bool | None = None) -> str:
    """QLineEdit / QTextEdit / QComboBox 共用玻璃表单字段（弹窗等）。"""
    sheet = glass_input_stylesheet(radius=radius, dark=dark)
    for old, new in (
        ("QLineEdit, QTextEdit {", "QLineEdit, QTextEdit, QComboBox {"),
        ("QLineEdit:hover, QTextEdit:hover {", "QLineEdit:hover, QTextEdit:hover, QComboBox:hover {"),
        ("QLineEdit:focus, QTextEdit:focus {", "QLineEdit:focus, QTextEdit:focus, QComboBox:focus {"),
    ):
        sheet = sheet.replace(old, new)
    if _resolve_dark(dark):
        popup_bg = "rgba(0, 0, 0, 0.32)"
        popup_border = "rgba(255, 255, 255, 0.14)"
        item_sel = "rgba(13, 148, 136, 0.18)"
    else:
        popup_bg = "rgba(255, 255, 255, 0.92)"
        popup_border = "rgba(0, 0, 0, 0.10)"
        item_sel = "rgba(13, 148, 136, 0.14)"
    return (
        sheet
        + f"""
QComboBox::drop-down {{
    border: none;
    width: 24px;
    background: transparent;
}}
QComboBox QAbstractItemView {{
    background-color: {popup_bg};
    border: 1px solid {popup_border};
    border-radius: {radius}px;
    padding: 4px;
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    padding: 4px 8px;
    min-height: 22px;
    border-radius: 4px;
}}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{
    background-color: {item_sel};
}}"""
    )


def glass_combo_stylesheet(
    *,
    down_arrow_path: str,
    radius: int = 10,
    dark: bool | None = None,
    font_size: int = 14,
    min_height: int = 20,
    padding: str = "6px 32px 6px 10px",
    drop_down_width: int = 28,
) -> str:
    """下拉框玻璃内嵌样式（MQTT / 网关等表单）。"""
    down_arrow_path = down_arrow_path.replace("\\", "/")
    resolved_dark = _resolve_dark(dark)
    if resolved_dark:
        bg = "rgba(0, 0, 0, 0.28)"
        popup_bg = "rgba(0, 0, 0, 0.32)"
        color = "rgba(255, 255, 255, 0.92)"
        border = "rgba(255, 255, 255, 0.14)"
        border_hover = "rgba(255, 255, 255, 0.22)"
        popup_border = "rgba(255, 255, 255, 0.14)"
        item_sel = "rgba(13, 148, 136, 0.18)"
        drop_divider = "rgba(255, 255, 255, 0.12)"
        top_border = f"\n    border-top: 1px solid {glass_highlight_border(dark=True)};"
        hover_border_rule = f"border-color: {border_hover};"
        focus_border_rule = "border-color: #0D9488;"
    else:
        bg = "#ffffff"
        popup_bg = "#ffffff"
        color = "#262626"
        border = "rgba(0, 0, 0, 0.14)"
        border_hover = "rgba(0, 0, 0, 0.22)"
        popup_border = "rgba(0, 0, 0, 0.12)"
        item_sel = "rgba(13, 148, 136, 0.14)"
        drop_divider = "rgba(0, 0, 0, 0.10)"
        top_border = ""
        hover_border_rule = f"border: 1px solid {border_hover};"
        focus_border_rule = "border: 1px solid #0D9488;"
    return f"""QComboBox {{
    background-color: {bg};
    color: {color};
    border: 1px solid {border};{top_border}
    border-radius: {radius}px;
    padding: {padding};
    font-size: {font_size}px;
    min-height: {min_height}px;
}}
QComboBox:hover {{
    {hover_border_rule}
}}
QComboBox:focus {{
    {focus_border_rule}
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    border-left: 1px solid {drop_divider};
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
    color: {color};
    border: 1px solid {popup_border};
    border-radius: {radius}px;
    padding: 4px;
    selection-background-color: {item_sel};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    padding: 6px 10px;
    min-height: 22px;
    border-radius: 4px;
}}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{
    background-color: {item_sel};
}}"""
