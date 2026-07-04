"""QSS styles: file dialog.

注意：以下为基础（深色）样式，浅色模式由 light_patches.py 自动补丁转换。
主色调：绿色 #0D9488（用于确认按钮和超链接）
"""

from __future__ import annotations

from utils.design_tokens import color, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    elevated = color("surface-elevated", dark=True)
    border = color("border", dark=True)
    r = radius("md")
    return {
            'dialog': f"""QDialog {{
                    background: {elevated};
                    border: 1px solid {border};
                    border-radius: {r}px;
                }}""",
            'title': "color: #ffffff; font-size: 16px; font-weight: bold; background: transparent;",
            'label': "color: #ffffff; font-size: 14px; background: transparent;",
            'input': """QLineEdit {
                    background: rgba(255, 255, 255, 0.1);
                    border: 1px solid rgba(255, 255, 255, 0.2);
                    border-radius: 4px;
                    color: white;
                    font-size: 14px;
                    padding: 6px 8px;
                }
                QComboBox {
                    background: rgba(255, 255, 255, 0.1);
                    border: 1px solid rgba(255, 255, 255, 0.2);
                    border-radius: 4px;
                    color: white;
                    font-size: 14px;
                    padding: 6px 8px;
                }
                QComboBox QAbstractItemView {
                    background: #222427;
                    border: none;
                    color: white;
                    outline: none;
                }
                QComboBox QAbstractItemView::item {
                    padding: 4px 8px;
                    margin: 0;
                }
                QComboBox QAbstractItemView::item:hover {
                    background: rgba(255, 255, 255, 0.05);
                }
                QComboBox QAbstractItemView::item:selected {
                    background: rgba(13, 148, 136, 0.2);
                }""",
            'hyperlink': """QPushButton {
                    color: #0D9488;
                    text-decoration: underline;
                    font-size: 12px;
                    background: transparent;
                    border: none;
                }
                QPushButton:hover {
                    color: #14B8A6;
                }""",
            'cancel_button': """QPushButton {
                    background: rgba(100, 100, 100, 0.5);
                    color: white;
                    border: none;
                    border-radius: 4px;
                    padding: 6px 16px;
                    font-size: 14px;
                }
                QPushButton:hover {
                    background: rgba(120, 120, 120, 0.6);
                }""",
            'confirm_button': """QPushButton {
                    background: #0D9488;
                    color: white;
                    border: none;
                    border-radius: 4px;
                    padding: 6px 16px;
                    font-size: 14px;
                }
                QPushButton:hover {
                    background: #14B8A6;
                }""",
        }
