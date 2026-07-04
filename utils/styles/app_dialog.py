"""QSS styles: app_dialog — 全项目统一弹窗壳层（标题栏 / 关闭 / 内容区）。"""

from __future__ import annotations

from utils.design_tokens import color, font_stack, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    _ = down_arrow_path, calendar_path
    elevated = color("surface-elevated", dark=True)
    fg = color("foreground", dark=True)
    muted = color("muted", dark=True)
    header = color("surface", dark=True)
    border = color("border", dark=True)
    primary = color("primary", dark=True)
    r = radius("md")
    r_lg = radius("lg")
    return {
        "shell": f"""QDialog {{
    background: {elevated};
    color: {fg};
    border: 1px solid {border};
    border-radius: {r_lg}px;
    font-family: {font_stack('ui')};
}}""",
        "header_bar": f"""QWidget#DialogHeaderBar {{
    background: {header};
    border: none;
    border-top-left-radius: {r_lg}px;
    border-top-right-radius: {r_lg}px;
    border-bottom: 1px solid {border};
    min-height: 40px;
    max-height: 40px;
}}""",
        "header_title": f"""color: {fg};
font-size: 12px;
font-weight: 600;
background: transparent;""",
        "close_button": f"""QPushButton#DialogHeaderCloseBtn {{
    background: transparent;
    color: {muted};
    border: none;
    font-size: 14px;
    padding: 1px 6px;
    border-radius: {r}px;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
}}
QPushButton#DialogHeaderCloseBtn:hover {{
    background: {color('input-bg', dark=True)};
    color: {fg};
}}
QPushButton#DialogHeaderCloseBtn:pressed {{
    background: rgba(13, 148, 136, 0.22);
    color: {fg};
}}""",
        "content": "background: transparent; border: none;",
        "path_label": f"color: {muted}; font-size: 12px; background: transparent;",
        "path_input": f"""QLineEdit {{
    background: {color('input-bg', dark=True)};
    color: {fg};
    border: 1px solid {border};
    border-radius: {r}px;
    padding: 6px 10px;
    font-size: 13px;
}}""",
        "file_list": f"""QListWidget {{
    background: {color('input-bg', dark=True)};
    color: {fg};
    border: 1px solid {border};
    border-radius: {r}px;
    padding: 4px;
    font-size: 13px;
    outline: none;
}}
QListWidget::item {{
    padding: 6px 8px;
    border-radius: {r - 2}px;
}}
QListWidget::item:selected {{
    background: rgba(13, 148, 136, 0.35);
    color: {fg};
}}
QListWidget::item:hover {{
    background: rgba(255, 255, 255, 0.06);
}}""",
        "nav_button": f"""QPushButton {{
    background: transparent;
    color: {fg};
    border: 1px solid {border};
    border-radius: {r}px;
    padding: 6px 12px;
    font-size: 13px;
}}
QPushButton:hover {{
    border-color: {primary};
    color: {primary};
}}""",
        "primary_button": f"""QPushButton {{
    background: {primary};
    color: {color('on-primary', dark=True)};
    border: none;
    border-radius: {r}px;
    padding: 8px 18px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: {color('primary-hover', dark=True)};
}}""",
        "secondary_button": f"""QPushButton {{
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
    }
