"""QSS styles: datetime picker.

注意：以下为基础（深色）样式，浅色模式由 light_patches.py 自动补丁转换。
主色调：绿色 #0D9488（用于保存按钮、焦点边框、选中项）
"""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    calendar_path = calendar_path.replace("\\", "/")
    return {
            'container': """
                QFrame {
                    background-color: #2a2a2a;
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 0 8px;
                }
                QFrame:hover {
                    border-color: #505050;
                }
                QFrame:focus {
                    border-color: #0D9488;
                    outline: none;
                }
            """,
            'label': """
                QLabel {
                    color: white;
                    font-size: 12px;
                    padding: 4px 0;
                }
            """,
            'focus_in': """
                QFrame {
                    background-color: #2a2a2a;
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 0 8px;
                }
            """,
            'focus_out': """
                QFrame {
                    background-color: #2a2a2a;
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 0 8px;
                }
                QFrame:hover {
                    border-color: #505050;
                }
            """,
            'save_button': """
                QPushButton {
                    background-color: #0D9488;
                    color: white;
                    border: none;
                    border-radius: 3px;
                    padding: 5px;
                    font-size: 12px;
                    height: 25px;
                }
                QPushButton:pressed {
                    background-color: #0F766E;
                }
                QPushButton:hover {
                    background-color: #14B8A6;
                }
            """,
            'cancel_button': """
                QPushButton {
                    background-color: #404040;
                    color: white;
                    border: none;
                    border-radius: 3px;
                    padding: 5px;
                    font-size: 12px;
                    height: 25px;
                }
                QPushButton:pressed {
                    background-color: #303030;
                }
                QPushButton:hover {
                    background-color: #505050;
                }
            """,
            'list': """
                QListWidget {
                    background-color: #2a2a2a;
                    color: white;
                    border: 1px solid #404040;
                    border-radius: 3px;
                    padding: 0;
                }
                QListWidget::item {
                    padding: 3px;
                    text-align: center;
                    height: 20px;
                    font-size: 12px;
                }
                QListWidget::item:selected {
                    background-color: #0D9488;
                    color: white;
                }
            """,
            'calendar': """
                QCalendarWidget {
                    border: none;
                }
                QCalendarWidget QWidget {
                    alternate-background-color: transparent;
                }
                QCalendarWidget QAbstractItemView {
                    border: none;
                    outline: none;
                }
                QCalendarWidget QHeaderView {
                    border: none;
                }
                QCalendarWidget QSpinBox {
                    border: 1px solid #404040;
                    border-radius: 3px;
                }
                QCalendarWidget QComboBox {
                    border: 1px solid #404040;
                    border-radius: 3px;
                }
                QCalendarWidget QComboBox::drop-down {
                    border: none;
                }
                QCalendarWidget QComboBox::down-arrow {
                    image: url(%s);
                    width: 12px;
                    height: 12px;
                }
                QCalendarWidget QToolButton {
                    border: none;
                    padding: 2px;
                }
            """ % calendar_path.replace('\\', '/'),
        }
