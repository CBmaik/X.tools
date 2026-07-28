"""设备卡片（FileCard）主题样式 — 简约精致，对齐 Teal design tokens。"""

from __future__ import annotations

from PyQt6.QtGui import QColor

from utils.design_tokens import color, primary_rgba, radius
from utils.theme_palette import is_app_dark, text_muted

FILE_CARD_HEIGHT_PX = 100


def _card_radius() -> int:
    return radius("md")


def _card_border_color(*, focused: bool = False, hovered: bool = False) -> str:
    dark = is_app_dark()
    if focused:
        return primary_rgba(0.50, dark=dark)
    if hovered:
        return color("border", dark=dark)
    return color("border-subtle", dark=dark)


def card_background_color(*, focused: bool = False, hovered: bool = False) -> str:
    dark = is_app_dark()
    if focused:
        return primary_rgba(0.12, dark=dark) if dark else primary_rgba(0.14, dark=False)
    if hovered:
        return color("surface-inset", dark=dark)
    return color("surface-elevated", dark=dark)


def _surface_block(*, focused: bool = False, hovered: bool = False, bg: str | None = None) -> str:
    fill = bg if bg is not None else card_background_color(focused=focused, hovered=hovered)
    border = _card_border_color(focused=focused, hovered=hovered)
    r = _card_radius()
    return f"""
            QWidget#FileCardSurface {{
                background: {fill};
                border-radius: {r}px;
                border: 1px solid {border};
            }}
            QWidget#FileCardSurface QLabel#FileCardTitle,
            QWidget#FileCardSurface QLabel#FileCardMeta {{
                border: none;
                background: transparent;
                padding: 0;
                margin: 0;
            }}
        """


def card_background_stylesheet(*, focused: bool = False, hovered: bool = False) -> str:
    return _surface_block(focused=focused, hovered=hovered)


def file_name_label_stylesheet(*, focused: bool = False) -> str:
    """设备名：主层级，高对比、略大字号。"""
    dark = is_app_dark()
    if dark and focused:
        fg = color("foreground", dark=True)
    elif dark:
        fg = color("foreground", dark=True)
    else:
        fg = color("foreground", dark=False)
    return f"""
        background: transparent;
        border: none;
        color: {fg};
        font-size: 14px;
        font-weight: 600;
        padding: 0;
        margin: 0;
    """


def meta_label_stylesheet(*, margin_top: str = "0px") -> str:
    """次要字段（devKey / devSn / 发布时间）：降权字号与 muted 色。"""
    dark = is_app_dark()
    # 深色：弱于 secondary 的 slate；浅色：muted，避免与标题抢视觉
    fg = "#94A3B8" if dark else color("muted", dark=False)
    return f"""
        background: transparent;
        border: none;
        color: {fg};
        font-size: 11px;
        font-weight: 400;
        padding: 0;
        margin: 0;
        margin-top: {margin_top};
    """


def drag_hint_stylesheet() -> str:
    return f"""
        background: transparent;
        color: {text_muted()};
        font-size: 10px;
        font-weight: 400;
        padding: 2px 0;
    """


class CardMetricColors:
    """Quiet metric row palette: accent dot + weak label + stronger value."""

    __slots__ = ("accent", "label_fg", "value_fg")

    def __init__(self, accent: QColor, label_fg: QColor, value_fg: QColor) -> None:
        self.accent = QColor(accent)
        self.label_fg = QColor(label_fg)
        self.value_fg = QColor(value_fg)


def _metric_text_colors() -> tuple[QColor, QColor]:
    dark = is_app_dark()
    if dark:
        return QColor("#94A3B8"), QColor(232, 241, 244, 224)
    return QColor(color("muted", dark=False)), QColor(color("foreground", dark=False))


def points_metric_colors() -> CardMetricColors:
    label_fg, value_fg = _metric_text_colors()
    accent = QColor("#38BDF8") if is_app_dark() else QColor("#0284C7")
    return CardMetricColors(accent, label_fg, value_fg)


def event_metric_colors() -> CardMetricColors:
    label_fg, value_fg = _metric_text_colors()
    accent = QColor("#F59E0B") if is_app_dark() else QColor("#D97706")
    return CardMetricColors(accent, label_fg, value_fg)


def services_metric_colors() -> CardMetricColors:
    label_fg, value_fg = _metric_text_colors()
    accent = QColor("#14B8A6") if is_app_dark() else QColor("#0D9488")
    return CardMetricColors(accent, label_fg, value_fg)


def disabled_metric_colors() -> CardMetricColors:
    label_fg, value_fg = _metric_text_colors()
    accent = QColor("#DC2626") if is_app_dark() else QColor("#B91C1C")
    # 禁用行：标签略带警示色，无数字时仍可读
    if is_app_dark():
        label_fg = QColor("#FCA5A5")
    else:
        label_fg = QColor("#B91C1C")
    return CardMetricColors(accent, label_fg, value_fg)


def gateway_prefix_styles(tag: str) -> str | None:
    pill = radius("pill")
    if is_app_dark():
        styles = {
            "vega": (
                "background-color: rgba(56, 189, 248, 0.10);"
                "color: rgba(186, 230, 253, 0.92);"
                "font-size: 10px;"
                "font-weight: 600;"
                "padding: 2px 8px;"
                f"border-radius: {pill}px;"
                "border: 1px solid rgba(56, 189, 248, 0.40);"
            ),
            "echo": (
                "background-color: rgba(167, 139, 250, 0.10);"
                "color: rgba(221, 214, 254, 0.92);"
                "font-size: 10px;"
                "font-weight: 600;"
                "padding: 2px 8px;"
                f"border-radius: {pill}px;"
                "border: 1px solid rgba(167, 139, 250, 0.40);"
            ),
        }
    else:
        styles = {
            "vega": (
                "background-color: rgba(56, 189, 248, 0.12);"
                "color: #0369a1;"
                "font-size: 10px;"
                "font-weight: 600;"
                "padding: 2px 8px;"
                f"border-radius: {pill}px;"
                "border: 1px solid rgba(56, 189, 248, 0.35);"
            ),
            "echo": (
                "background-color: rgba(167, 139, 250, 0.12);"
                "color: #6d28d9;"
                "font-size: 10px;"
                "font-weight: 600;"
                "padding: 2px 8px;"
                f"border-radius: {pill}px;"
                "border: 1px solid rgba(167, 139, 250, 0.35);"
            ),
        }
    return styles.get(tag)


def press_background_stylesheet() -> str:
    dark = is_app_dark()
    return _surface_block(bg=color("surface-elevated", dark=dark), hovered=True)


def drag_background_stylesheet() -> str:
    dark = is_app_dark()
    if dark:
        return _surface_block(bg=primary_rgba(0.22, dark=True), focused=True)
    return _surface_block(bg="#F0FDFA", focused=True)


def success_highlight_outer_qss() -> str:
    alpha = 0.12 if is_app_dark() else 0.16
    return f"""
        border: 1px solid {primary_rgba(0.35, dark=is_app_dark())};
        border-radius: {_card_radius()}px;
        background: {primary_rgba(alpha, dark=is_app_dark())};
    """


def success_highlight_surface_qss() -> str:
    return f"""
        QWidget#FileCardSurface {{
            background: {primary_rgba(0.28, dark=is_app_dark())};
            border-radius: {_card_radius()}px;
            border: 1px solid {primary_rgba(0.40, dark=is_app_dark())};
        }}
    """
