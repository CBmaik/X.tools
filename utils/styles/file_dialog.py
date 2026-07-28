"""QSS styles: file dialog.

注意：以下为基础（深色）样式，浅色模式由 light_patches / dialog_light_styles 补丁。
"""

from __future__ import annotations

from utils.design_tokens import color, font_stack, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    _ = down_arrow_path, calendar_path
    r_xs = radius("xs")
    r_md = radius("md")
    r_lg = radius("lg")
    fg = color("foreground", dark=True)
    primary = color("primary", dark=True)
    primary_hover = color("primary-hover", dark=True)
    on_primary = color("on-primary", dark=True)
    elevated = color("surface-elevated", dark=True)
    sel = color("selection-bg", dark=True)
    return {
        "dialog": f"""QDialog {{
                    background: transparent;
                    border: none;
                    border-radius: {r_lg}px;
                    font-family: {font_stack('ui')};
                }}""",
        "title": f"color: {fg}; font-size: 16px; font-weight: bold; background: transparent;",
        "label": f"color: {fg}; font-size: 14px; background: transparent;",
        "input": f"""QLineEdit {{
                    background: rgba(255, 255, 255, 0.1);
                    border: 1px solid rgba(255, 255, 255, 0.2);
                    border-radius: {r_xs}px;
                    color: {fg};
                    font-size: 14px;
                    padding: 6px 8px;
                }}
                QComboBox {{
                    background: rgba(255, 255, 255, 0.1);
                    border: 1px solid rgba(255, 255, 255, 0.2);
                    border-radius: {r_xs}px;
                    color: {fg};
                    font-size: 14px;
                    padding: 6px 8px;
                }}
                QComboBox QAbstractItemView {{
                    background: {elevated};
                    border: none;
                    color: {fg};
                    outline: none;
                }}
                QComboBox QAbstractItemView::item {{
                    padding: 4px 8px;
                    margin: 0;
                }}
                QComboBox QAbstractItemView::item:hover {{
                    background: rgba(255, 255, 255, 0.05);
                }}
                QComboBox QAbstractItemView::item:selected {{
                    background: {sel};
                }}""",
        "hyperlink": f"""QPushButton {{
                    color: {primary};
                    text-decoration: underline;
                    font-size: 12px;
                    background: transparent;
                    border: none;
                }}
                QPushButton:hover {{
                    color: {primary_hover};
                }}""",
        "cancel_button": f"""QPushButton {{
                    background: rgba(100, 100, 100, 0.5);
                    color: {on_primary};
                    border: none;
                    border-radius: {r_xs}px;
                    padding: 6px 16px;
                    font-size: 14px;
                }}
                QPushButton:hover {{
                    background: rgba(120, 120, 120, 0.6);
                }}""",
        "confirm_button": f"""QPushButton {{
                    background: {primary};
                    color: {on_primary};
                    border: none;
                    border-radius: {r_md}px;
                    padding: 6px 16px;
                    font-size: 14px;
                }}
                QPushButton:hover {{
                    background: {primary_hover};
                }}""",
    }
