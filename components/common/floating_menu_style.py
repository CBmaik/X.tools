"""设备文件卡片三点菜单的悬浮层视觉规范（全应用复用）。

四角圆角由 RoundedPopupShellMixin 自绘实色底板；QSS 宿主保持透明以免盖住圆角。
"""

from __future__ import annotations

from utils.design_tokens import color, radius
from utils.theme_palette import is_app_dark


def floating_menu_radius_px() -> int:
    return int(radius("lg"))


def floating_menu_fill_css() -> str:
    """浅色纯白；深色 elevated。"""
    dark = is_app_dark()
    if dark:
        return color("surface-elevated", dark=True)
    return color("surface", dark=False)


def floating_menu_border_css() -> str:
    dark = is_app_dark()
    border = color("border", dark=dark)
    if not border or border == "transparent":
        border = color("border-subtle", dark=dark)
    return border


def floating_menu_item_hover_css() -> str:
    dark = is_app_dark()
    if dark:
        return "rgba(255,255,255,0.10)"
    return "rgba(0,0,0,0.06)"


def floating_menu_text_css() -> str:
    return color("foreground", dark=is_app_dark())


def floating_menu_muted_css() -> str:
    return color("muted", dark=is_app_dark())


def floating_menu_qmenu_stylesheet() -> str:
    """CommonMenu：宿主透明，圆角实色由 paintEvent 绘制。"""
    r_item = radius("sm")
    hover = floating_menu_item_hover_css()
    text = floating_menu_text_css()
    return f"""
        QMenu {{
            background-color: transparent;
            border: none;
            padding: 6px;
            font-size: 10pt;
        }}
        QMenu::item {{
            padding: 8px 18px 8px 14px;
            color: {text};
            border-radius: {r_item}px;
            font-size: 10pt;
        }}
        QMenu::item:selected {{
            background-color: {hover};
        }}
        QMenu::separator {{
            height: 1px;
            margin: 4px 10px;
            background: {floating_menu_border_css()};
        }}
    """


def floating_menu_popup_host_qss(object_name: str) -> str:
    """Popup 宿主透明：四角圆角由 RoundedPopupShellMixin 自绘。"""
    return f"""
    QFrame#{object_name}, QWidget#{object_name} {{
        background: transparent;
        border: none;
    }}
    """
