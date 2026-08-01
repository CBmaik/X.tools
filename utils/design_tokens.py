"""集中 design tokens（扁平商业化 Teal 主题，深色/浅色显式成对）。"""

from __future__ import annotations

from typing import Literal, TypedDict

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
    "sync_loop_bg",
    "sync_loop_fg",
    "sync_change_bg",
    "sync_change_fg",
    "read_write_r_bg",
    "read_write_r_fg",
    "read_write_w_bg",
    "read_write_w_fg",
    "read_write_rw_bg",
    "read_write_rw_fg",
    "status-info",
    "status-success",
    "status-warning",
    "status-danger",
    "status-muted",
    "status-secondary",
]

RadiusName = Literal["xs", "sm", "md", "lg", "xl", "pill", "window"]
SpacingName = Literal["xs", "sm", "md", "lg", "xl"]
FontKind = Literal["ui", "mono"]
ShadowName = Literal["sm", "md", "window"]
MotionDurationName = Literal["tab", "capsule_slide"]

# 对话区字号刻度（px；写入 QTextDocument 时由 normalize_stylesheet_fonts 转 pt）
CHAT_BODY_PX = 14
CHAT_META_PX = 11
CHAT_THINKING_PX = 13
CHAT_CODE_PX = 12
CHAT_TITLE_PX = 16
CHAT_APP_PT = 10.5  # 应用默认字号（略大于 10，中文更清晰）

# 对话区间距（过程紧 / 结果疏 / 回合间隔）
CHAT_GAP_PROCESS = 2
CHAT_GAP_RESULT = 16
CHAT_GAP_TURN = 10


class ShadowSpec(TypedDict):
    """自绘投影规格：pad 为透明边距，blur_steps 为软化层数。"""

    pad: int
    blur_steps: int
    offset_y: int
    alpha: int  # 0–255，最外层近似总强度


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
    "sync_loop_bg": "#1E3A8A",
    "sync_loop_fg": "#DBEAFE",
    "sync_change_bg": "#6B21A8",
    "sync_change_fg": "#F3E8FF",
    "read_write_r_bg": "#334155",
    "read_write_r_fg": "#CBD5E1",
    "read_write_w_bg": "#9A3412",
    "read_write_w_fg": "#FED7AA",
    "read_write_rw_bg": "#14532D",
    "read_write_rw_fg": "#BBF7D0",
    "status-info": "#0D9488",
    "status-success": "#10B981",
    "status-warning": "#F59E0B",
    "status-danger": "#F87171",
    "status-muted": "#94A3B8",
    "status-secondary": "#2DD4BF",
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
    "border": "#E0E8E8",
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
    "sync_loop_bg": "#DBEAFE",
    "sync_loop_fg": "#1E40AF",
    "sync_change_bg": "#F3E8FF",
    "sync_change_fg": "#7E22CE",
    "read_write_r_bg": "#E2E8F0",
    "read_write_r_fg": "#475569",
    "read_write_w_bg": "#FED7AA",
    "read_write_w_fg": "#9A3412",
    "read_write_rw_bg": "#BBF7D0",
    "read_write_rw_fg": "#14532D",
    "status-info": "#0D9488",
    "status-success": "#059669",
    "status-warning": "#D97706",
    "status-danger": "#DC2626",
    "status-muted": "#64748B",
    "status-secondary": "#14B8A6",
}

_RADIUS: dict[str, int] = {
    "xs": 4,
    "sm": 6,
    "md": 8,
    "lg": 12,
    "xl": 16,
    "pill": 15,
    "window": 10,
}
_SPACING: dict[str, int] = {"xs": 4, "sm": 8, "md": 16, "lg": 24, "xl": 32}
_MOTION_DURATION: dict[str, int] = {"tab": 160, "capsule_slide": 220}

# 中文优先：避免 Segoe 拉丁 + YaHei 汉字笔画粗细割裂
_FONT_UI = (
    '"Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", '
    '"Segoe UI Variable Text", "Segoe UI", sans-serif'
)
_FONT_MONO = (
    '"Cascadia Mono", "Cascadia Code", Consolas, "Courier New", '
    '"Microsoft YaHei UI", monospace'
)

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

# pad / blur_steps / offset_y / base geometry per elevation level
_SHADOW_BASE: dict[str, dict[str, int]] = {
    # 收敛：更小 pad / 更弱 alpha，避免弹窗投影「探出」主窗口可视区
    "sm": {"pad": 5, "blur_steps": 6, "offset_y": 1},
    "md": {"pad": 7, "blur_steps": 6, "offset_y": 2},
    "window": {"pad": 8, "blur_steps": 6, "offset_y": 2},
}
# peak alpha (0-255) by theme — 克制，深色略强
_SHADOW_ALPHA_DARK: dict[str, int] = {"sm": 55, "md": 65, "window": 70}
_SHADOW_ALPHA_LIGHT: dict[str, int] = {"sm": 28, "md": 34, "window": 38}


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


def motion_duration(name: MotionDurationName = "tab") -> int:
    return int(_MOTION_DURATION[name])


def font_stack(kind: FontKind = "ui") -> str:
    return _FONT_MONO if kind == "mono" else _FONT_UI


def font_families(kind: FontKind = "ui") -> list[str]:
    """解析 font_stack 为 QFont.setFamilies 可用的族名列表。"""
    raw = font_stack(kind)
    out: list[str] = []
    for part in raw.split(","):
        name = part.strip().strip('"').strip("'")
        if not name:
            continue
        low = name.lower()
        if low in {"sans-serif", "serif", "monospace", "cursive", "fantasy", "system-ui"}:
            continue
        out.append(name)
    return out


def shadow_spec(name: ShadowName, *, dark: bool | None = None) -> ShadowSpec:
    """Return paint-ready drop-shadow spec for chrome / dialog shells."""
    if name not in _SHADOW_BASE:
        raise KeyError(f"unknown shadow token: {name!r}")
    resolved = _resolve_dark(dark)
    base = _SHADOW_BASE[name]
    alpha_map = _SHADOW_ALPHA_DARK if resolved else _SHADOW_ALPHA_LIGHT
    return ShadowSpec(
        pad=int(base["pad"]),
        blur_steps=int(base["blur_steps"]),
        offset_y=int(base["offset_y"]),
        alpha=int(alpha_map[name]),
    )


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

