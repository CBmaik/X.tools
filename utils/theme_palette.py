"""应用主题色板：深色→浅色样式变换与语义化颜色。"""

from __future__ import annotations

import copy
import re
from typing import Dict

from utils.design_tokens import ACCENT_BG_HEX, color, font_stack, primary_rgba

_ON_ACCENT_TEXT = "__THEME_ON_ACCENT_TEXT__"

# 按「长串优先」排列，避免短 hex 误替换（兜底 legacy QSS）
_HEX_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("#0f1419", "#f5f7f7"),
    ("#1a1f26", "#ffffff"),
    ("#242b33", "#eef2f2"),
    ("#2a3441", "#e0e8e8"),  # border → light border-subtle（保留分割线可见）
    ("#151a21", "#ffffff"),
    ("#1a2129", "#f5f7f7"),
    ("#1e2630", "#ffffff"),
    ("#000000", "#f5f7f7"),
    ("#222427", "#ffffff"),
    ("#222222", "#ffffff"),
    ("#171717", "#f5f7f7"),
    ("#121316", "#ffffff"),
    ("#141414", "#fafafa"),
    ("#14171c", "#f5f7f7"),
    ("#1a1c1f", "#ffffff"),
    ("#1f1f1f", "#ffffff"),
    ("#2e3033", "#eef2f2"),
    ("#35383c", "#eef2f2"),
    ("#3a3d40", "#e0e0e0"),
    ("#3c3f44", "#d9d9d9"),
    ("#0c0c0c", "#d4d4d4"),
    ("#303030", "#e8e8e8"),
    ("#404040", "#d9d9d9"),
    ("#2a2a2a", "#f5f7f7"),
    ("#252628", "#dfe6e5"),
    ("#f0fdfa", "#f5f7f7"),
)

_RGBA_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("rgba(255, 255, 255, 0.92)", "rgba(28, 36, 35, 0.92)"),
    ("rgba(255, 255, 255, 0.9)", "rgba(28, 36, 35, 0.88)"),
    ("rgba(255, 255, 255, 0.85)", "rgba(28, 36, 35, 0.82)"),
    ("rgba(255, 255, 255, 0.75)", "rgba(28, 36, 35, 0.72)"),
    ("rgba(255, 255, 255, 0.55)", "rgba(90, 102, 100, 0.85)"),
    ("rgba(255, 255, 255, 0.5)", "rgba(90, 102, 100, 0.80)"),
    ("rgba(255, 255, 255, 0.45)", "rgba(90, 102, 100, 0.75)"),
    ("rgba(255, 255, 255, 0.32)", "rgba(0, 0, 0, 0.08)"),
    ("rgba(255, 255, 255, 0.3)", "rgba(0, 0, 0, 0.06)"),
    ("rgba(255, 255, 255, 0.22)", "rgba(0, 0, 0, 0.06)"),
    ("rgba(255, 255, 255, 0.2)", "rgba(0, 0, 0, 0.05)"),
    ("rgba(255, 255, 255, 0.16)", "rgba(0, 0, 0, 0.04)"),
    ("rgba(255, 255, 255, 0.14)", "rgba(0, 0, 0, 0.04)"),
    ("rgba(255, 255, 255, 0.12)", "rgba(0, 0, 0, 0.03)"),
    ("rgba(255, 255, 255, 0.1)", "rgba(0, 0, 0, 0.03)"),
    ("rgba(255, 255, 255, 0.08)", "rgba(0, 0, 0, 0.02)"),
    ("rgba(255, 255, 255, 0.06)", "rgba(0, 0, 0, 0.02)"),
    ("rgba(255, 255, 255, 0.05)", "rgba(0, 0, 0, 0.02)"),
    ("rgba(255, 255, 255, 0.04)", "rgba(0, 0, 0, 0.01)"),
    ("rgba(255, 255, 255, 0.02)", "rgba(0, 0, 0, 0.01)"),
    ("rgba(34, 36, 39, 0.9)", "rgba(255, 255, 255, 0.98)"),
    ("rgba(34, 36, 39, 0.8)", "rgba(255, 255, 255, 0.96)"),
    ("rgba(60, 63, 68, 0.9)", "rgba(238, 242, 242, 0.98)"),
    ("rgba(26, 28, 31, 0.95)", "rgba(255, 255, 255, 0.98)"),
    ("rgba(80, 80, 80, 0.6)", "rgba(0, 0, 0, 0.08)"),
    ("rgba(80, 80, 80, 0.55)", "rgba(0, 0, 0, 0.06)"),
    ("rgba(80, 80, 80, 0.4)", "rgba(0, 0, 0, 0.04)"),
    ("rgba(96, 96, 96, 0.6)", "rgba(0, 0, 0, 0.06)"),
    ("rgba(128, 128, 128, 0.5)", "rgba(0, 0, 0, 0.05)"),
    ("rgba(13, 148, 136, 0.55)", "rgba(13, 148, 136, 0.45)"),
    ("rgba(13, 148, 136, 0.45)", "rgba(13, 148, 136, 0.35)"),
    ("rgba(13, 148, 136, 0.35)", "rgba(13, 148, 136, 0.25)"),
    ("rgba(13, 148, 136, 0.18)", "rgba(13, 148, 136, 0.14)"),
    ("rgba(13, 148, 136, 0.14)", "rgba(13, 148, 136, 0.12)"),
)

_WORD_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("color: #cccccc", "color: #5A6664"),
    ("#c7c7c7", "#5A6664"),
    ("#e8e8e8", "#1C2423"),
    ("#5e5e5e", "#5A6664"),
    ("color: #E8F1F4", "color: #1C2423"),
    ("color: #e8f1f4", "color: #1C2423"),
)

_ACCENT_PATTERN = "|".join(sorted(ACCENT_BG_HEX, key=len, reverse=True))


def _protect_on_accent_text(style: str) -> str:
    """保留强调色按钮上的白字，避免被浅色变换误改。"""
    protected = style
    patterns = (
        rf"(background(?:-color)?\s*:\s*#(?:{_ACCENT_PATTERN})[^;{{}}]*?(?:[^;{{}}]*;)*?\s*)color:\s*white\b",
        rf"(background(?:-color)?\s*:\s*#(?:{_ACCENT_PATTERN})[^;{{}}]*?(?:[^;{{}}]*;)*?\s*)color:\s*#ffffff\b",
        rf"(selection-background-color\s*:\s*#(?:0[Dd]9488|007acc)[^;{{}}]*?(?:[^;{{}}]*;)*?\s*)selection-color:\s*#ffffff\b",
        rf"(selection-background-color\s*:\s*#(?:0[Dd]9488|007acc)[^;{{}}]*?(?:[^;{{}}]*;)*?\s*)selection-color:\s*white\b",
    )
    for pattern in patterns:
        protected = re.sub(
            pattern,
            rf"\1color: {_ON_ACCENT_TEXT}",
            protected,
            flags=re.IGNORECASE,
        )
    protected = protected.replace("color: white;", "color: #1C2423;")
    protected = protected.replace("color: white", "#1C2423")
    return protected.replace(_ON_ACCENT_TEXT, "#FFFFFF")


def transform_style_to_light(style: str) -> str:
    """将深色 QSS 转为浅色可读样式。"""
    if not style:
        return style
    result = _protect_on_accent_text(style)
    for dark, light in _RGBA_REPLACEMENTS:
        result = result.replace(dark, light)
    for dark, light in _HEX_REPLACEMENTS:
        result = result.replace(dark, light)
        result = result.replace(dark.upper(), light)
    for dark, light in _WORD_REPLACEMENTS:
        result = result.replace(dark, light)
    # 深色主题白箭头 → 浅色主题深色箭头（勿误伤已是 *_dark / *_light 的路径）
    if "down_arrow_dark.svg" not in result and "down_arrow_light.svg" not in result:
        result = result.replace("down_arrow.svg", "down_arrow_dark.svg")
    return result.replace(_ON_ACCENT_TEXT, "#FFFFFF")


def transform_style_dict(style_dict: Dict[str, str]) -> Dict[str, str]:
    return {key: transform_style_to_light(value) for key, value in style_dict.items()}


def clone_style_categories(style_manager, categories: tuple[str, ...]) -> Dict[str, Dict[str, str]]:
    palettes: Dict[str, Dict[str, str]] = {}
    for category in categories:
        attr = f"{category}_styles"
        source = getattr(style_manager, attr, None)
        if isinstance(source, dict):
            palettes[category] = copy.deepcopy(source)
    return palettes


STYLE_CATEGORIES: tuple[str, ...] = (
    "window",
    "tab",
    "button",
    "publish_control",
    "form",
    "toggle_switch",
    "mqtt_page",
    "scrollbar",
    "confirm_dialog",
    "app_dialog",
    "mqtt_message_popup",
    "file_dialog",
    "gateway_dialog",
    "model_import_dialog",
    "point_detail_dialog",
    "subscribe_settings_dialog",
)


def is_app_dark() -> bool:
    from utils.style_manager import global_style_manager

    return bool(getattr(global_style_manager, "is_dark_mode", True))


def surface_primary() -> str:
    if is_app_dark():
        from utils.dark_theme_tokens import SURFACE

        return SURFACE
    return color("surface", dark=False)


def surface_elevated() -> str:
    return color("surface-elevated", dark=is_app_dark())


def surface_device_list() -> str:
    if is_app_dark():
        from utils.dark_theme_tokens import SURFACE_INSET

        return SURFACE_INSET
    return "#F5F7F7"


def surface_publish_panel() -> str:
    if is_app_dark():
        from utils.dark_theme_tokens import SURFACE_PUBLISH

        return SURFACE_PUBLISH
    return color("surface-publish", dark=False)


def _device_list_scrollbar_qss(*, bg: str) -> str:
    if is_app_dark():
        handle = "rgba(255, 255, 255, 0.22)"
        handle_hover = "rgba(255, 255, 255, 0.38)"
        handle_pressed = primary_rgba(0.55, dark=True)
    else:
        handle = "rgba(0, 0, 0, 0.18)"
        handle_hover = "rgba(0, 0, 0, 0.28)"
        handle_pressed = primary_rgba(0.45, dark=False)
    return f"""
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 0;
                border: none;
                border-radius: 3px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle};
                border: none;
                border-radius: 3px;
                min-height: 24px;
                margin: 0;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {handle_hover};
            }}
            QScrollBar::handle:vertical:pressed {{
                background: {handle_pressed};
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0;
                background: transparent;
                border: none;
            }}
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {{
                background: transparent;
                border: none;
            }}
        """


def device_list_panel_stylesheet() -> str:
    bg = surface_device_list()
    scrollbar = _device_list_scrollbar_qss(bg=bg)
    return f"""
            QScrollArea {{
                background-color: {bg};
                border: none;
            }}
            QScrollArea::viewport {{
                background-color: {bg};
            }}
            QWidget#DeviceListScrollContent {{
                background-color: {bg};
            }}
            {scrollbar}
        """


def publish_panel_background_stylesheet() -> str:
    bg = surface_publish_panel()
    return f"""
            background: {bg};
            border: none;
            border-radius: 12px;
        """


def surface_sidebar() -> str:
    return color("surface-elevated", dark=is_app_dark())


def text_primary() -> str:
    return color("foreground", dark=is_app_dark())


def text_secondary() -> str:
    return color("muted", dark=is_app_dark()) if not is_app_dark() else "rgba(232, 241, 244, 0.75)"


def text_header() -> str:
    return color("foreground", dark=is_app_dark())


def text_muted() -> str:
    return color("muted", dark=is_app_dark())


def chrome_icon_color() -> str:
    return text_primary()


def required_field_label_html(text: str) -> str:
    return (
        f"<span style='color:{color('destructive', dark=is_app_dark())};'>*</span> "
        f"<span style='color:{text_secondary()};'>{text}</span>"
    )


def gateway_result_html_colors() -> dict[str, str]:
    primary = color("primary", dark=is_app_dark())
    if is_app_dark():
        return {
            "key": primary,
            "sep": "rgba(255,255,255,0.45)",
            "val": color("foreground", dark=True),
            "plain": "rgba(232,241,244,0.85)",
        }
    return {
        "key": color("primary-hover", dark=False),
        "sep": "rgba(0,0,0,0.35)",
        "val": color("foreground", dark=False),
        "plain": color("muted", dark=False),
    }


def divider_color() -> str:
    from utils.design_tokens import color

    return color("border-subtle", dark=is_app_dark())


def splitter_handle_stylesheet(*, vertical: bool = False) -> str:
    """分割条默认隐藏，悬停时极淡显示便于拖拽。"""
    hover = primary_rgba(0.14, dark=is_app_dark())
    dim = "height" if vertical else "width"
    return f"""
        QSplitter::handle {{
            background-color: transparent;
            {dim}: 2px;
            border: none;
        }}
        QSplitter::handle:hover {{
            background-color: {hover};
        }}
    """


def splitter_handle_highlighted_stylesheet(*, vertical: bool = False) -> str:
    """分割条延迟高亮样式：光标停留500ms后展示更明显的颜色。"""
    highlighted = primary_rgba(0.55, dark=is_app_dark())
    dim = "height" if vertical else "width"
    return f"""
        QSplitter::handle {{
            background-color: {highlighted};
            {dim}: 2px;
            border: none;
        }}
        QSplitter::handle:hover {{
            background-color: {highlighted};
        }}
    """


def main_splitter_stylesheet() -> str:
    return splitter_handle_stylesheet(vertical=False)


def title_label_stylesheet() -> str:
    return f"""
        color: {text_primary()};
        font-size: 16px;
        font-weight: bold;
        font-family: {font_stack("ui")};
        padding: 8px 0;
    """


def page_surface_stylesheet(*, radius: str = "") -> str:
    base = f"background: {surface_primary()};"
    if radius:
        return f"{base} {radius}"
    return base
