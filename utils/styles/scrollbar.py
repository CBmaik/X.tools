"""QSS styles: scrollbar — 6px 细滚动条。"""

from __future__ import annotations

from utils.design_tokens import color, primary_rgba


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    track = color("border-subtle", dark=True)
    handle = "rgba(255, 255, 255, 0.22)"
    handle_hover = "rgba(255, 255, 255, 0.38)"
    handle_pressed = primary_rgba(0.55, dark=True)
    handle_disabled = "rgba(255, 255, 255, 0.10)"
    primary = color("primary", dark=True)
    primary_hover = color("primary-hover", dark=True)
    return {
        "custom_scrollbar": f"""QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 0;
                border: none;
                border-radius: 3px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle};
                border: none;
                border-radius: 3px;
                min-height: 24px;
                margin: 0;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {handle_hover};
            }}
            QScrollBar::handle:vertical:pressed {{
                background: {handle_pressed};
            }}
            QScrollBar::handle:vertical:disabled {{
                background: {handle_disabled};
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0px;
                width: 0px;
                border: none;
                background: transparent;
            }}
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            QScrollBar:horizontal {{
                background: transparent;
                height: 6px;
                margin: 0;
                border: none;
                border-radius: 3px;
            }}
            QScrollBar::handle:horizontal {{
                background: {handle};
                border: none;
                border-radius: 3px;
                min-width: 24px;
                margin: 0;
            }}
            QScrollBar::handle:horizontal:hover {{
                background: {handle_hover};
            }}
            QScrollBar::handle:horizontal:pressed {{
                background: {handle_pressed};
            }}
            QScrollBar::handle:horizontal:disabled {{
                background: {handle_disabled};
            }}
            QScrollBar::add-line:horizontal,
            QScrollBar::sub-line:horizontal {{
                height: 0px;
                width: 0px;
                border: none;
                background: transparent;
            }}
            QScrollBar::add-page:horizontal,
            QScrollBar::sub-page:horizontal {{
                background: transparent;
            }}""",
        "time_picker_scrollbar": f"""QScrollBar:vertical {{
                background: transparent;
                width: 4px;
                margin: 0;
            }}
            QScrollBar::handle:vertical {{
                background: {primary};
                border-radius: 2px;
                min-height: 20px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {primary_hover};
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0;
                background: transparent;
            }}
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {{
                background: transparent;
            }}""",
        "custom_scroll_area": """QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollArea QWidget {
                background: transparent;
            }""",
    }
