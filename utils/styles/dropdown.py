"""QSS styles: dropdown."""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    return {
            'menu': """QWidget {
                background: #222427;
                border: none;
                border-radius: 8px;
                padding: 0;
            }""",
            'button': """QPushButton {
                background: transparent;
                color: white;
                border: none;
                text-align: left;
                padding: 4px 16px;
                font-size: 14px;
                border-radius: 4px;
                margin: 0 4px;
                min-height: 28px;
            }
            QPushButton:pressed {
                background: rgba(149, 165, 166, 0.3);
            }
            QPushButton:hover {
                background: rgba(149, 165, 166, 0.2);
            }""",
        }
