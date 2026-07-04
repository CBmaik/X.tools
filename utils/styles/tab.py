"""QSS styles: tab — 无分割线，active 仅用面色 + 字重区分。"""

from __future__ import annotations

from utils.design_tokens import color, font_stack, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    elevated = color("surface-elevated", dark=True)
    muted = color("muted", dark=True)
    fg = color("foreground", dark=True)
    primary = color("primary", dark=True)
    bg = color("background", dark=True)
    return {
        "normal": f"""background: transparent;
border: none;
border-radius: {radius('sm')}px;""",
        "active": f"""background: {elevated};
border: none;
border-radius: {radius('sm')}px;""",
        "label_active": f"""background: transparent;
border: none;
color: {primary};
font-size: 14px;
font-weight: 600;
font-family: {font_stack('ui')};""",
        "label_inactive": f"""background: transparent;
border: none;
color: {muted};
font-size: 14px;
font-weight: 500;
font-family: {font_stack('ui')};""",
        "top_container": "background: transparent; border: none;",
        "bar_container": f"background: {bg}; border: none;",
    }
