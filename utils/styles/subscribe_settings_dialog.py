"""QSS styles: subscribe_settings_dialog."""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    return {
            "dialog": """QDialog {
    background: transparent;
    color: rgba(255, 255, 255, 0.92);
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QWidget {
    background: transparent;
}""",
            "form_label": """color: rgba(255, 255, 255, 0.72);
font-size: 13px;
background: transparent;""",
            "section_title": """font-size: 15px;
font-weight: 600;
color: rgba(255, 255, 255, 0.96);
padding: 0 0 0 11px;
margin: 0;
border: none;
border-left: 3px solid rgba(13, 148, 136, 0.85);
background: transparent;""",
            "hint_icon": """QPushButton#SubscribeWriteMapHintIcon {
    background: transparent;
    color: rgba(245, 197, 24, 0.92);
    border: 1px solid rgba(245, 197, 24, 0.5);
    border-radius: 7px;
    font-size: 9px;
    font-weight: 600;
    padding: 0;
    min-width: 14px; max-width: 14px;
    min-height: 14px; max-height: 14px;
}
QPushButton#SubscribeWriteMapHintIcon:hover {
    background: rgba(245, 197, 24, 0.14);
    color: rgba(255, 214, 102, 1);
    border-color: rgba(245, 197, 24, 0.75);
}""",
            "write_map_input": """QLineEdit#SubscribeWriteMapInput {
    background: transparent;
    color: rgba(255, 255, 255, 0.95);
    border: none;
    border-radius: 0px;
    padding: 9px 11px;
    font-size: 13px;
    selection-background-color: rgba(13, 148, 136, 0.35);
    selection-color: #ffffff;
}
QLineEdit#SubscribeWriteMapInput:focus {
    border: none;
    background: rgba(13, 148, 136, 0.08);
}""",
            "write_map_pair": """QFrame#SubscribeWriteMapPair {
    background: #262626;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 8px;
}""",
            "write_map_sep": """background: rgba(255, 255, 255, 0.08);
border: none;
max-width: 1px;""",
            "write_map_arrow": """color: rgba(13, 148, 136, 0.55);
font-size: 15px;
font-weight: 600;
letter-spacing: 1px;
padding: 0 4px;
min-width: 22px;
background: transparent;""",
            "write_map_add_btn": """QPushButton {
    background: rgba(45, 58, 52, 0.95);
    color: rgba(127, 212, 174, 0.98);
    border: 1px solid rgba(13, 148, 136, 0.38);
    border-radius: 8px;
    font-size: 20px;
    font-weight: 600;
    padding: 0;
}
QPushButton:hover {
    background: rgba(13, 148, 136, 0.14);
    border-color: rgba(13, 148, 136, 0.55);
}
QPushButton:pressed {
    background: rgba(13, 148, 136, 0.22);
}
QPushButton:disabled {
    color: #555;
    border-color: #333;
    background: #252525;
}""",
            "write_map_remove_btn": """QPushButton {
    background: rgba(52, 40, 40, 0.95);
    color: rgba(232, 160, 160, 0.98);
    border: 1px solid rgba(200, 90, 90, 0.35);
    border-radius: 8px;
    font-size: 20px;
    font-weight: 600;
    padding: 0;
}
QPushButton:hover {
    background: rgba(200, 80, 80, 0.12);
    border-color: rgba(220, 100, 100, 0.5);
}
QPushButton:pressed {
    background: rgba(200, 80, 80, 0.2);
}
QPushButton:disabled {
    color: #555;
    border-color: #333;
    background: #252525;
}""",
            "tip_type_selected": """QPushButton {
    background: rgba(13, 148, 136, 0.85);
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton:hover {
    background: rgba(13, 148, 136, 1);
}
QPushButton:pressed {
    background: rgba(46, 160, 119, 1);
}""",
            "tip_type_unselected": """QPushButton {
    background: #262626;
    color: rgba(255, 255, 255, 0.82);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 6px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton:hover {
    background: #2e2e2e;
    border-color: rgba(255, 255, 255, 0.16);
}""",
            "divider": """QFrame#SubscribeSettingsDivider {
    background: rgba(255, 255, 255, 0.07);
    border: none;
    max-height: 1px;
    min-height: 1px;
}""",
        }
