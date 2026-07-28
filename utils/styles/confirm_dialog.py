"""QSS styles: confirm dialog — 无边框弹窗。"""

from __future__ import annotations

from utils.design_tokens import color, font_stack, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    fg = color("foreground", dark=True)
    destructive = color("destructive", dark=True)
    on_primary = color("on-primary", dark=True)
    muted = color("muted", dark=True)
    r = radius("md")
    # 确认操作统一危险语义（destructive），深浅一致
    destructive_hover = "#B91C1C"
    return {
        "dialog": f"""QDialog {{
                    background: transparent;
                    border: none;
                    border-radius: {radius('lg')}px;
                    font-family: {font_stack('ui')};
                }}""",
        "title": f"color: {fg}; font-size: 16px; font-weight: 600; background: transparent;",
        "message": f"""color: {fg};
                    font-size: 14px;
                    background: transparent;
                    border: none;
                    padding: 6px 4px;""",
        "cancel_button": f"""QPushButton {{
                    background: transparent;
                    color: {muted};
                    border: none;
                    border-radius: {r}px;
                    padding: 8px 18px;
                    font-size: 14px;
                }}
                QPushButton:hover {{
                    color: {fg};
                    background: {color('input-bg', dark=True)};
                }}""",
        "confirm_button": f"""QPushButton {{
                    background: {destructive};
                    color: {on_primary};
                    border: none;
                    border-radius: {r}px;
                    padding: 8px 18px;
                    font-size: 14px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background: {destructive_hover};
                }}""",
    }
