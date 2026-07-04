"""集中 design tokens（扁平商业化 Teal 主题，深色/浅色显式成对）。"""

from __future__ import annotations

from typing import Literal

ColorName = Literal[
    "primary",
    "primary-hover",
    "on-primary",
    "secondary",
    "accent",
    "destructive",
    "background",
    "surface",
    "surface-elevated",
    "surface-inset",
    "surface-publish",
    "foreground",
    "muted",
    "border",
    "border-subtle",
    "link",
    "ring",
    "input-bg",
    "input-bg-hover",
    "input-bg-focus",
    "input-inset-hover",
    "input-inset-focus",
    "selection-bg",
    "focus-ring-bg",
]

RadiusName = Literal["sm", "md", "lg"]
SpacingName = Literal["xs", "sm", "md", "lg", "xl"]
FontKind = Literal["ui", "mono"]

_DARK_COLORS: dict[str, str] = {
    "primary": "#0D9488",
    "primary-hover": "#14B8A6",
    "on-primary": "#FFFFFF",
    "secondary": "#14B8A6",
    "accent": "#EA580C",
    "destructive": "#DC2626",
    "background": "#0F1419",
    "surface": "#1A1F26",
    "surface-elevated": "#242B33",
    "surface-inset": "#1A1F26",
    "surface-publish": "#242B33",
    "foreground": "#E8F1F4",
    "muted": "#64748B",
    "border": "#2A3441",
    "border-subtle": "#1E2630",
    "link": "#14B8A6",
    "ring": "#0D9488",
    "input-bg": "#151A21",
    "input-bg-hover": "#1A2129",
    "input-bg-focus": "#1E2630",
    "input-inset-hover": "#1A2129",
    "input-inset-focus": "rgba(13, 148, 136, 0.20)",
    "selection-bg": "rgba(13, 148, 136, 0.35)",
    "focus-ring-bg": "rgba(13, 148, 136, 0.20)",
}

_LIGHT_COLORS: dict[str, str] = {
    "primary": "#0D9488",
    "primary-hover": "#0F766E",
    "on-primary": "#FFFFFF",
    "secondary": "#14B8A6",
    "accent": "#EA580C",
    "destructive": "#DC2626",
    "background": "#F5F7F7",
    "surface": "#FFFFFF",
    "surface-elevated": "#EEF2F2",
    "surface-inset": "#DFE6E5",
    "surface-publish": "#EEF2F2",
    "foreground": "#1C2423",
    "muted": "#5A6664",
    "border": "transparent",
    "border-subtle": "#E0E8E8",
    "link": "#0D9488",
    "ring": "#0D9488",
    "input-bg": "#FFFFFF",
    "input-bg-hover": "#F5F7F7",
    "input-bg-focus": "#FFFFFF",
    "input-inset-hover": "#D5DDDC",
    "input-inset-focus": "rgba(13, 148, 136, 0.14)",
    "selection-bg": "rgba(13, 148, 136, 0.20)",
    "focus-ring-bg": "rgba(13, 148, 136, 0.10)",
}

_RADIUS: dict[str, int] = {"sm": 6, "md": 8, "lg": 12}
_SPACING: dict[str, int] = {"xs": 4, "sm": 8, "md": 16, "lg": 24, "xl": 32}

_FONT_UI = '"Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif'
_FONT_MONO = "Consolas, 'Cascadia Mono', 'Courier New', monospace"

# 强调色按钮列表（浅色变换时保护白字）
ACCENT_BG_HEX = frozenset(
    {
        "0d9488",
        "14b8a6",
        "0f766e",
        "007acc",
        "0078d4",
        "0098ff",
        "005a9e",
        "ea580c",
        "d73a49",
        "f9627d",
        "b31d28",
        "6a737d",
        "848c96",
        "4e555d",
        "1668dc",
        "39bd8b",
    }
)


def _resolve_dark(dark: bool | None) -> bool:
    if dark is not None:
        return dark
    from utils.theme_palette import is_app_dark

    return is_app_dark()


def color(name: ColorName, *, dark: bool | None = None) -> str:
    palette = _DARK_COLORS if _resolve_dark(dark) else _LIGHT_COLORS
    return palette[name]


def radius(name: RadiusName) -> int:
    return _RADIUS[name]


def spacing(name: SpacingName) -> int:
    return _SPACING[name]


def font_stack(kind: FontKind = "ui") -> str:
    return _FONT_MONO if kind == "mono" else _FONT_UI


def primary_rgba(alpha: float, *, dark: bool | None = None) -> str:
    """Primary teal as rgba for QSS overlays."""
    _ = dark
    r, g, b = 13, 148, 136
    return f"rgba({r}, {g}, {b}, {alpha})"


def border_none() -> str:
    """结构/卡片默认：无边框，靠面色区分层次。"""
    return "border: none;"


def input_border_default(*, dark: bool | None = None) -> str:
    """输入框默认边框：深色模式无边框，浅色模式有淡边框。"""
    resolved = _resolve_dark(dark)
    if resolved:
        return "none"
    return "1px solid rgba(0, 0, 0, 0.12)"


def input_border_focus(*, dark: bool | None = None) -> str:
    """输入框聚焦：极淡描边，避免强线条感。"""
    _ = dark
    return f"1px solid {primary_rgba(0.28, dark=dark)}"


def state_layer_hover(*, dark: bool | None = None) -> str:
    """交互 hover 状态层（浅色 teal overlay，深色 white overlay）。"""
    if _resolve_dark(dark):
        return "rgba(255, 255, 255, 0.08)"
    return primary_rgba(0.06, dark=False)


def state_layer_pressed(*, dark: bool | None = None) -> str:
    """交互 pressed 状态层。"""
    if _resolve_dark(dark):
        return "rgba(0, 0, 0, 0.34)"
    return primary_rgba(0.12, dark=False)
