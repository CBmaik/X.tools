"""设备卡片（FileCard）主题样式 — 扁平商业化。"""

from __future__ import annotations

from utils.design_tokens import color, primary_rgba, radius
from utils.theme_palette import is_app_dark, text_muted, text_primary, text_secondary


def card_background_color(*, focused: bool = False, hovered: bool = False) -> str:
    dark = is_app_dark()
    if focused:
        if dark:
            return primary_rgba(0.14, dark=True)
        else:
            return primary_rgba(0.20, dark=False)
    if hovered:
        return color("surface-inset", dark=dark)
    return color("surface-elevated", dark=dark)



def card_background_stylesheet(*, focused: bool = False, hovered: bool = False) -> str:
    bg = card_background_color(focused=focused, hovered=hovered)
    r = radius("sm")
    return f"""
            QWidget#FileCardSurface {{
                background: {bg};
                border-radius: {r}px;
                border: none;
            }}
            QWidget#FileCardSurface QLabel#FileCardTitle,
            QWidget#FileCardSurface QLabel#FileCardMeta {{
                border: none;
                background: transparent;
                padding: 0;
                margin: 0;
            }}
        """


def file_name_label_stylesheet(*, focused: bool = False) -> str:
    if is_app_dark() and focused:
        fg = color("foreground", dark=True)
    elif is_app_dark():
        fg = text_primary()
    else:
        fg = color("foreground", dark=False)
    return f"""
        background: transparent;
        border: none;
        color: {fg};
        font-size: 14px;
        font-weight: bold;
        padding: 0;
        margin: 0;
    """


def meta_label_stylesheet(*, margin_top: str = "0px") -> str:
    fg = text_secondary() if is_app_dark() else color("muted", dark=False)
    return f"""
        background: transparent;
        border: none;
        color: {fg};
        font-size: 12px;
        font-weight: normal;
        padding: 0;
        margin: 0;
        margin-top: {margin_top};
    """


def drag_hint_stylesheet() -> str:
    return f"""
        background: transparent;
        color: {text_muted()};
        font-size: 10px;
        padding: 2px 0;
    """


def points_tag_stylesheet() -> str:
    if is_app_dark():
        return """
            background: rgba(52, 152, 219, 0.14);
            color: rgba(255, 255, 255, 0.85);
            font-size: 10px;
            font-weight: normal;
            padding: 1px 5px;
            border-radius: 2px;
            border: none;
        """
    return """
        background: rgba(52, 152, 219, 0.12);
        color: #1565a8;
        font-size: 10px;
        font-weight: normal;
        padding: 1px 5px;
        border-radius: 2px;
        border: none;
    """


def event_tag_stylesheet() -> str:
    if is_app_dark():
        return """
            background: rgba(255, 165, 0, 0.14);
            color: rgba(255, 255, 255, 0.85);
            font-size: 10px;
            font-weight: normal;
            padding: 1px 5px;
            border-radius: 2px;
            border: none;
        """
    return """
        background: rgba(255, 165, 0, 0.14);
        color: #9a6200;
        font-size: 10px;
        font-weight: normal;
        padding: 1px 5px;
        border-radius: 2px;
        border: none;
    """


def services_tag_stylesheet() -> str:
    if is_app_dark():
        return """
            background: rgba(13, 148, 136, 0.14);
            color: rgba(255, 255, 255, 0.85);
            font-size: 10px;
            font-weight: normal;
            padding: 1px 5px;
            border-radius: 2px;
            border: none;
        """
    return """
        background: rgba(13, 148, 136, 0.14);
        color: #0F766E;
        font-size: 10px;
        font-weight: normal;
        padding: 1px 5px;
        border-radius: 2px;
        border: none;
    """


def disabled_tag_stylesheet() -> str:
    if is_app_dark():
        return """
            background: rgba(231, 76, 60, 0.16);
            color: rgba(255, 255, 255, 0.85);
            font-size: 10px;
            font-weight: normal;
            padding: 1px 5px;
            border-radius: 2px;
            border: none;
        """
    return """
        background: rgba(231, 76, 60, 0.12);
        color: #b83226;
        font-size: 10px;
        font-weight: normal;
        padding: 1px 5px;
        border-radius: 2px;
        border: none;
    """


def gateway_prefix_styles(tag: str) -> str | None:
    if is_app_dark():
        styles = {
            "vega": (
                "background-color: rgba(56, 189, 248, 0.12);"
                "color: rgba(186, 230, 253, 0.95);"
                "font-size: 10px;"
                "font-weight: 600;"
                "padding: 1px 5px;"
                "border-radius: 6px;"
                "border: 1px solid rgba(56, 189, 248, 0.55);"
            ),
            "echo": (
                "background-color: rgba(167, 139, 250, 0.12);"
                "color: rgba(221, 214, 254, 0.95);"
                "font-size: 10px;"
                "font-weight: 600;"
                "padding: 1px 5px;"
                "border-radius: 6px;"
                "border: 1px solid rgba(167, 139, 250, 0.55);"
            ),
        }
    else:
        styles = {
            "vega": (
                "background-color: rgba(56, 189, 248, 0.18);"
                "color: #0369a1;"
                "font-size: 10px;"
                "font-weight: 600;"
                "padding: 1px 5px;"
                "border-radius: 6px;"
                "border: 1px solid rgba(56, 189, 248, 0.45);"
            ),
            "echo": (
                "background-color: rgba(167, 139, 250, 0.18);"
                "color: #6d28d9;"
                "font-size: 10px;"
                "font-weight: 600;"
                "padding: 1px 5px;"
                "border-radius: 6px;"
                "border: 1px solid rgba(167, 139, 250, 0.45);"
            ),
        }
    return styles.get(tag)


def press_background_stylesheet() -> str:
    dark = is_app_dark()
    bg = color("surface-elevated", dark=dark)
    return f"""
            QWidget#FileCardSurface {{
                background: {bg};
                border-radius: {radius('sm')}px;
                border: none;
            }}
        """


def drag_background_stylesheet() -> str:
    dark = is_app_dark()
    if dark:
        return f"""
            QWidget#FileCardSurface {{
                background: {primary_rgba(0.25, dark=True)};
                border-radius: {radius('sm')}px;
                border: none;
            }}
        """
    return f"""
        QWidget#FileCardSurface {{
            background: #F0FDFA;
            border-radius: {radius('sm')}px;
            border: none;
        }}
    """


def success_highlight_outer_qss() -> str:
    alpha = 0.14 if is_app_dark() else 0.20
    return f"""
        border: none;
        border-radius: {radius('sm')}px;
        background: {primary_rgba(alpha, dark=is_app_dark())};
    """


def success_highlight_surface_qss() -> str:
    return f"""
        QWidget#FileCardSurface {{
            background: {primary_rgba(0.35, dark=is_app_dark())};
            border-radius: {radius('sm')}px;
            border: none;
        }}
    """
