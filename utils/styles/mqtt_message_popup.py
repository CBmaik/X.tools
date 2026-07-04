"""QSS styles: mqtt_message_popup."""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    return {
            'dialog': """QDialog {
                    background: #000000;
                    border: 1px solid #333;
                    border-radius: 8px;
                }""",
            'custom_title_bar': """background: #000000;
padding: 6px 10px;
border-top-left-radius: 12px;
border-top-right-radius: 12px;
border-bottom: 1px solid #333;
min-height: 24px;
max-height: 24px;""",
            'custom_title_label': """color: #ffffff;
font-size: 14px;
font-weight: bold;""",
            'custom_close_button': """QPushButton {
background: transparent;
color: #888888;
border: none;
font-size: 16px;
padding: 2px 8px;
border-radius: 4px;
}
QPushButton:hover {
background: rgba(255, 255, 255, 0.1);
color: #ffffff;
}
QPushButton:pressed {
background: rgba(255, 0, 0, 0.3);
}""",
            'title': """color: #ffffff;
font-size: 16px;
font-weight: bold;
background: #000000;
padding: 10px;
border-radius: 4px;""",
            'title_bar': """background: #000000;
padding: 8px 0;
border-bottom: 1px solid #333;""",
            'content_area': """background: #000000;
border-radius: 4px;
padding: 10px;""",
            'message': """color: #ffffff;
font-size: 14px;
background: #000000;
padding: 8px;
border-radius: 4px;""",
            'meta_info': "color: #888888; font-size: 12px; background: transparent;",
            'countdown': "color: #666666; font-size: 12px; background: transparent;",
        }
