"""QSS styles: window — 无边框分区，靠面色区分层次。"""

from __future__ import annotations

from utils.design_tokens import color, font_stack


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    bg = color("background", dark=True)
    surface = color("surface", dark=True)
    elevated = color("surface-elevated", dark=True)
    fg = color("foreground", dark=True)
    return {
        "main_window": f"background: {bg}; border-radius: 10px; border: none;",
        "left_container": f"background: {surface}; border: none;",
        "right_container": f"background: {bg}; border: none;",
        "sidebar": f"background: {elevated}; border: none;",
        "model_import_dialog": f"QDialog {{ background-color: {bg}; color: {fg}; font-family: {font_stack('ui')}; border: none; }}",
        "gateway_container": f"QDialog {{ background-color: {elevated}; color: {fg}; font-family: {font_stack('ui')}; border: none; }}",
        "detail_dialog": f"QDialog {{ background-color: {color('surface', dark=False)}; color: {color('foreground', dark=False)}; border: none; }}",
        "subscribe_settings_dialog": f"QDialog {{ background-color: {elevated}; color: {fg}; font-family: {font_stack('ui')}; border: none; }}",
    }
