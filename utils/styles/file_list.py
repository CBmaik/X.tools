"""QSS styles: file_list."""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    return {
            'container': """background: transparent;
border-radius: 8px;
margin: 0 8px;""",
            'button': """QPushButton {
                border: none;
                background: transparent;
                border-radius: 4px;
                min-width: 26px;
                min-height: 20px;
                padding: 2px 4px;
            }
            QPushButton:pressed {
                background: rgba(255, 255, 255, 0.2);
            }
            QPushButton:focus {
                outline: none;
            }
            QPushButton:focus-visible {
                outline: none;
                background: rgba(13, 148, 136, 0.3);
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.1);
            }""",
        }
