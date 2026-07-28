"""QSS styles: window — 无边框分区，靠面色区分层次。"""

from __future__ import annotations

from utils.design_tokens import color, font_stack, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    bg = color("background", dark=True)
    surface = color("surface", dark=True)
    elevated = color("surface-elevated", dark=True)
    fg = color("foreground", dark=True)
    # 背景由 GatewayContainer.paintEvent 绘制圆角；此处透明以免盖住圆角四角
    r_lg = radius("lg")
    return {
        "main_window": f"background: {bg}; border-radius: {radius('window')}px; border: none;",
        "left_container": f"background: {surface}; border: none;",
        "right_container": f"background: {bg}; border: none;",
        "sidebar": f"background: {elevated}; border: none;",
        # 弹窗底板由 RoundedDialogShellMixin.paintEvent 绘制，QSS 保持透明
        "model_import_dialog": (
            f"QDialog {{"
            f" background-color: transparent;"
            f" color: {fg};"
            f" font-family: {font_stack('ui')};"
            f" border: none;"
            f" border-radius: {r_lg}px;"
            f" }}"
        ),
        "gateway_container": (
            f"QDialog {{"
            f" background-color: transparent;"
            f" color: {fg};"
            f" font-family: {font_stack('ui')};"
            f" border: none;"
            f" border-radius: {r_lg}px;"
            f" }}"
        ),
        "detail_dialog": (
            f"QDialog {{"
            f" background-color: transparent;"
            f" color: {fg};"
            f" border: none;"
            f" border-radius: {r_lg}px;"
            f" }}"
        ),
        "subscribe_settings_dialog": (
            f"QDialog {{"
            f" background-color: transparent;"
            f" color: {fg};"
            f" font-family: {font_stack('ui')};"
            f" border: none;"
            f" border-radius: {r_lg}px;"
            f" }}"
        ),
    }
