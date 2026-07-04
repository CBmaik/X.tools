"""QSS styles: point_detail_dialog."""

from __future__ import annotations

from utils.design_tokens import color


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    elevated = color("surface-elevated", dark=True)
    return {
            'dialog': f"QDialog {{ background-color: {elevated}; }}",
            'title': """color: rgba(255, 255, 255, 0.95);
font-size: 16px;
font-weight: 600;
background: transparent;""",
            'content_panel': """QWidget#content_widget {
    background-color: transparent;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 10px;
}""",
            'scroll_area': """
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 8px;
                margin: 0;
            }
            QScrollBar::handle:vertical {
                background: rgba(255, 255, 255, 0.2);
                border-radius: 4px;
                min-height: 30px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(255, 255, 255, 0.35);
            }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0;
            }
        """,
            'section_header': """QLabel#PointDetailSectionHeader {
    color: rgba(13, 148, 136, 0.95);
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 0.3px;
    padding: 2px 0 8px 0;
    border-bottom: 1px solid rgba(13, 148, 136, 0.28);
    background: transparent;
}""",
            'section_header_label': """QLabel#PointDetailSectionHeader {
    color: rgba(13, 148, 136, 0.95);
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 0.3px;
    padding: 0;
    background: transparent;
}""",
            'section_header_row': """QWidget#PointDetailSectionHeaderRow {
    background: transparent;
    border: none;
    border-bottom: 1px solid rgba(13, 148, 136, 0.28);
    padding: 2px 0 8px 0;
}""",
            'sync_hint_icon': """QPushButton#PointDetailSyncHintIcon {
    background: transparent;
    color: rgba(245, 197, 24, 0.92);
    border: 1px solid rgba(245, 197, 24, 0.5);
    border-radius: 7px;
    font-size: 9px;
    font-weight: 600;
    padding: 0;
    min-width: 14px;
    max-width: 14px;
    min-height: 14px;
    max-height: 14px;
}
QPushButton#PointDetailSyncHintIcon:hover {
    background: rgba(245, 197, 24, 0.14);
    color: rgba(255, 214, 102, 1);
    border-color: rgba(245, 197, 24, 0.75);
}""",
            'info_value': """color: rgba(255, 255, 255, 0.92);
font-size: 13px;
font-family: Consolas, 'Cascadia Mono', 'Microsoft YaHei UI', sans-serif;
background: transparent;""",
            'sync_row': """QWidget#PointDetailSyncRow {
    background: rgba(255, 255, 255, 0.04);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 6px;
}""",
            'sync_index': """color: rgba(13, 148, 136, 0.9);
font-size: 13px;
font-weight: 600;
min-width: 28px;
background: transparent;""",
            'add_sync_btn': """QPushButton#PointDetailAddSyncBtn {
    background: rgba(13, 148, 136, 0.08);
    color: rgba(13, 148, 136, 0.95);
    border: 1px dashed rgba(13, 148, 136, 0.45);
    border-radius: 6px;
    padding: 8px 14px;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#PointDetailAddSyncBtn:hover {
    background: rgba(13, 148, 136, 0.16);
    border-color: rgba(13, 148, 136, 0.7);
    color: #ffffff;
}""",
            'delete_sync_btn': """QPushButton#PointDetailDeleteSyncBtn {
    background: rgba(255, 100, 100, 0.08);
    color: rgba(255, 120, 120, 0.9);
    border: 1px solid rgba(255, 100, 100, 0.25);
    border-radius: 6px;
    font-size: 16px;
    font-weight: 600;
    padding: 0;
}
QPushButton#PointDetailDeleteSyncBtn:hover {
    background: rgba(255, 100, 100, 0.18);
    border-color: rgba(255, 120, 120, 0.5);
    color: #ffffff;
}""",
            'btn_save': """QPushButton {
    background-color: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 9px 22px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #14B8A6;
}
QPushButton:pressed {
    background-color: #0F766E;
}
QPushButton:disabled {
    background-color: rgba(13, 148, 136, 0.35);
    color: rgba(255, 255, 255, 0.55);
}""",
            'btn_edit': """QPushButton {
    background-color: rgba(13, 148, 136, 0.12);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(13, 148, 136, 0.45);
    border-radius: 8px;
    padding: 9px 20px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: rgba(13, 148, 136, 0.22);
    border-color: rgba(13, 148, 136, 0.65);
}""",
            'btn_link': """QPushButton {
    background-color: transparent;
    color: rgba(255, 255, 255, 0.85);
    border: 1px solid rgba(255, 255, 255, 0.20);
    border-radius: 8px;
    font-size: 14px;
    font-weight: 500;
    padding: 9px 20px;
}
QPushButton:hover {
    color: #0D9488;
    border-color: rgba(13, 148, 136, 0.55);
    background-color: rgba(13, 148, 136, 0.08);
}""",
            'action_separator': """QFrame#PointDetailActionSeparator {
    background: rgba(255, 255, 255, 0.07);
    border: none;
    max-height: 1px;
    min-height: 1px;
}""",
        }
