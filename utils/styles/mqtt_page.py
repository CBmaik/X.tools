"""QSS styles: mqtt_page."""

from __future__ import annotations

from utils.design_tokens import color, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    r_xs = radius("xs")
    r_xl = radius("xl")
    primary = color("primary", dark=True)
    return {
            'page': f"""background: transparent;
border-top-left-radius: {r_xs}px;
border-top-right-radius: {r_xs}px;
border-bottom-left-radius: 0px;
border-bottom-right-radius: 0px;""",
            'left_title_container': f"""background: rgba(255, 255, 255, 0.11);
border-top-left-radius: {r_xs}px;
border-bottom-left-radius: 0px;""",
            'service_config_label': """color: white;
font-size: 18px;
font-weight: bold;""",
            'service_config_label_highlight': f"""color: {primary};
font-size: 18px;
font-weight: bold;""",
            'right_content_container': f"""background: transparent;
border-top-right-radius: {r_xs}px;
border-bottom-right-radius: 0px;""",
            'config_label': """color: white;
font-size: 24px;
font-weight: bold;
text-align: center;
letter-spacing: 1px;
margin-top: 0px;
margin-bottom: 12px;""",
            'section_card': f"""QFrame#MqttConfigSection {{
    background: rgba(255, 255, 255, 0.11);
    border: 1px solid rgba(255, 255, 255, 0.18);
    border-top: 1px solid rgba(255, 255, 255, 0.24);
    border-radius: {r_xl}px;
}}""",
            'section_accent': f"""QFrame#MqttSectionAccent {{
    background-color: {primary};
    border: none;
    border-radius: 2px;
    min-width: 3px;
    max-width: 3px;
}}""",
            'section_header': """QLabel#MqttSectionHeader {
    color: rgba(255, 255, 255, 0.95);
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 0.35px;
    background: transparent;
    padding: 0;
    margin: 0;
}""",
            'section_divider': """QFrame#MqttSectionDivider {
    background: rgba(255, 255, 255, 0.07);
    border: none;
    max-height: 1px;
    min-height: 1px;
}""",
            'mqtt_form_label': """color: rgba(255, 255, 255, 0.75);
font-size: 14px;
background: transparent;
min-width: 96px;""",
            'mqtt_form_input': """QLineEdit, QTextEdit {
    background-color: rgba(22, 24, 28, 0.88);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 6px;
    padding: 8px 10px;
    font-size: 14px;
    selection-background-color: rgba(13, 148, 136, 0.35);
}
QLineEdit:hover, QTextEdit:hover {
    background-color: rgba(26, 28, 32, 0.95);
    border-color: rgba(255, 255, 255, 0.22);
}
QLineEdit:focus, QTextEdit:focus {
    border-color: #0D9488;
    background-color: rgba(24, 26, 30, 0.98);
}""",
            'mqtt_form_combo': """QComboBox {
    background-color: rgba(22, 24, 28, 0.88);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 14px;
    min-height: 20px;
}
QComboBox:hover {
    border-color: rgba(255, 255, 255, 0.22);
}
QComboBox:focus {
    border-color: #0D9488;
}
QComboBox::drop-down {
    border: none;
    width: 26px;
}
QComboBox::down-arrow {
    image: url(%s);
    width: 12px;
    height: 12px;
}""" % down_arrow_path.replace('\\', '/'),
            'action_separator': """QFrame#MqttActionSeparator {
    background: rgba(255, 255, 255, 0.07);
    border: none;
    max-height: 1px;
    min-height: 1px;
}""",
            'action_btn_primary': """QPushButton#MqttActionButton {
    background-color: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 10px 22px 10px 18px;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.3px;
}
QPushButton#MqttActionButton:hover {
    background-color: #14B8A6;
}
QPushButton#MqttActionButton:pressed {
    background-color: #0F766E;
}
QPushButton#MqttActionButton:disabled {
    background-color: rgba(13, 148, 136, 0.35);
    color: rgba(255, 255, 255, 0.55);
}""",
            'action_btn_danger': """QPushButton#MqttActionButton {
    background-color: rgba(220, 72, 72, 0.88);
    color: #ffffff;
    border: 1px solid rgba(255, 120, 120, 0.35);
    border-radius: 8px;
    padding: 10px 22px 10px 18px;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.3px;
}
QPushButton#MqttActionButton:hover {
    background-color: rgba(235, 88, 88, 0.95);
    border-color: rgba(255, 140, 140, 0.5);
}
QPushButton#MqttActionButton:pressed {
    background-color: rgba(185, 55, 55, 1);
}
QPushButton#MqttActionButton:disabled {
    background-color: rgba(220, 72, 72, 0.35);
    color: rgba(255, 255, 255, 0.5);
}""",
            'action_btn_neutral': """QPushButton#MqttActionButton {
    background-color: rgba(255, 255, 255, 0.08);
    color: rgba(255, 255, 255, 0.9);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 8px;
    padding: 10px 22px 10px 18px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#MqttActionButton:hover {
    background-color: rgba(255, 255, 255, 0.14);
    border-color: rgba(255, 255, 255, 0.22);
}
QPushButton#MqttActionButton:pressed {
    background-color: rgba(255, 255, 255, 0.06);
}
QPushButton#MqttActionButton:disabled {
    color: rgba(255, 255, 255, 0.4);
}""",
            'action_btn_loading': """QPushButton#MqttActionButton {
    background-color: rgba(13, 148, 136, 0.22);
    color: #ffffff;
    border: 1px solid rgba(13, 148, 136, 0.55);
    border-radius: 8px;
    padding: 10px 22px 10px 18px;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.3px;
}
QPushButton#MqttActionButton:disabled {
    background-color: rgba(13, 148, 136, 0.22);
    color: #ffffff;
    border: 1px solid rgba(13, 148, 136, 0.55);
}""",
            'action_btn_primary_busy': """QPushButton#MqttActionButton {
    background-color: #0F766E;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 10px 22px 10px 34px;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.3px;
}
QPushButton#MqttActionButton:disabled {
    background-color: #0F766E;
    color: #ffffff;
}""",
            'log_container': """QWidget#MqttLogContainer {
    background: transparent;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 0px;
}""",
            'log_toolbar': """QWidget#MqttLogToolbar {
    background: transparent;
}""",
            'log_toolbar_hdivider': """QFrame#MqttLogToolbarDivider {
    background: rgba(255, 255, 255, 0.06);
    border: none;
}""",
            'log_clear_chip': """QPushButton {
    background-color: rgba(90, 160, 255, 0.12);
    color: #c8dcff;
    border: 1px solid rgba(90, 160, 255, 0.38);
    border-radius: 12px;
    font-size: 11px;
    font-weight: bold;
    padding: 0;
    margin: 0;
    text-align: center;
    outline: none;
}
QPushButton:hover {
    background-color: rgba(90, 160, 255, 0.24);
    color: #f0f6ff;
    border-color: rgba(120, 185, 255, 0.72);
}
QPushButton:pressed {
    background-color: rgba(90, 160, 255, 0.34);
    color: #ffffff;
    border-color: rgba(150, 200, 255, 0.85);
}
QPushButton:focus {
    outline: none;
}""",
            'log_status_toggle': """QPushButton#MqttLogToggle {
    background-color: transparent;
    color: rgba(255, 255, 255, 0.55);
    border: none;
    outline: none;
    font-size: 12px;
    font-weight: 500;
    font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
    padding: 2px 8px;
    border-radius: 0px;
}
QPushButton#MqttLogToggle:hover {
    background-color: rgba(255, 255, 255, 0.06);
    color: rgba(255, 255, 255, 0.88);
}
QPushButton#MqttLogToggle:pressed {
    background-color: rgba(255, 255, 255, 0.08);
    color: rgba(255, 255, 255, 0.92);
}
QPushButton#MqttLogToggle[logVisible="true"] {
    color: #0D9488;
}
QPushButton#MqttLogToggle[logVisible="true"]:hover {
    color: #14B8A6;
    background-color: rgba(13, 148, 136, 0.08);
}
QPushButton#MqttLogToggle:disabled {
    color: rgba(255, 255, 255, 0.28);
    background-color: transparent;
}
QPushButton#MqttLogToggle:focus {
    outline: none;
}""",
            'log_toolbar_vdivider': """background: rgba(255, 255, 255, 0.1);
border: none;
max-width: 1px;
min-width: 1px;""",
            'log_toolbar_combo': """QComboBox#MqttLogToolbarCombo {
    background-color: rgba(0, 0, 0, 0.28);
    color: rgba(255, 255, 255, 0.88);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-top: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 12px;
    padding: 1px 22px 1px 12px;
    font-size: 12px;
    height: 24px;
    min-height: 24px;
    max-height: 24px;
    outline: none;
}
QComboBox#MqttLogToolbarCombo:hover {
    background-color: rgba(0, 0, 0, 0.34);
    border-color: rgba(255, 255, 255, 0.22);
}
QComboBox#MqttLogToolbarCombo::drop-down {
    border: none;
    width: 22px;
    height: 22px;
    border-top-right-radius: 12px;
    border-bottom-right-radius: 12px;
    subcontrol-origin: padding;
    subcontrol-position: center right;
}
QComboBox#MqttLogToolbarCombo::down-arrow {
    image: url(%s);
    width: 10px;
    height: 10px;
}
QComboBox#MqttLogToolbarCombo:focus {
    border-color: rgba(13, 148, 136, 0.45);
    outline: none;
}
QComboBox#MqttLogToolbarCombo QAbstractItemView {
    background-color: rgba(0, 0, 0, 0.32);
    color: rgba(255, 255, 255, 0.9);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 12px;
    padding: 4px;
    font-size: 12px;
    outline: none;
}
QComboBox#MqttLogToolbarCombo QAbstractItemView::item {
    padding: 6px 10px;
    min-height: 22px;
    border-radius: 4px;
}
QComboBox#MqttLogToolbarCombo QAbstractItemView::item:hover,
QComboBox#MqttLogToolbarCombo QAbstractItemView::item:selected {
    background-color: rgba(13, 148, 136, 0.18);
}""" % down_arrow_path.replace('\\', '/'),
            'log_count_badge': """QLabel#MqttLogCountBadge {
    color: rgba(255, 255, 255, 0.58);
    font-size: 12px;
    font-weight: 500;
    padding: 0 12px;
    min-height: 24px;
    max-height: 24px;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
}""",
            'log_search_line': """QLineEdit#MqttLogSearchLine {
    background: rgba(0, 0, 0, 0.28);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-top: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 12px;
    font-size: 12px;
    padding: 0 28px 0 30px;
    height: 24px;
    min-height: 24px;
    max-height: 24px;
    min-width: 160px;
    outline: none;
    text-align: left;
}
QLineEdit#MqttLogSearchLine:hover {
    border-color: rgba(255, 255, 255, 0.16);
}
QLineEdit#MqttLogSearchLine:focus {
    border-color: rgba(13, 148, 136, 0.5);
    outline: none;
}
QLineEdit#MqttLogSearchLine::placeholder {
    color: rgba(255, 255, 255, 0.38);
    text-align: left;
}""",
            'log_icon_btn': """QPushButton#MqttLogIconBtn {
    background-color: rgba(0, 0, 0, 0.28);
    color: rgba(255, 255, 255, 0.75);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-top: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 12px;
    font-size: 12px;
    outline: none;
}
QPushButton#MqttLogIconBtn:hover {
    background-color: rgba(0, 0, 0, 0.34);
    color: rgba(255, 255, 255, 0.95);
    border-color: rgba(255, 255, 255, 0.22);
}
QPushButton#MqttLogIconBtn:pressed {
    background-color: rgba(0, 0, 0, 0.40);
}""",
            'log_text_edit': """QTextEdit#MqttLogTextEdit {
    background: transparent;
    color: rgba(255, 255, 255, 0.84);
    font-family: 'Consolas', 'Cascadia Mono', 'Microsoft YaHei UI', monospace;
    font-size: 12px;
    border: none;
    padding: 12px 14px;
    selection-background-color: rgba(255, 213, 79, 0.30);
    selection-color: #000000;
}
QTextEdit#MqttLogTextEdit:focus {
    outline: none;
}""",
            'log_plain_edit': """QPlainTextEdit#MqttLogPlainEdit {
    background: transparent;
    color: rgba(255, 255, 255, 0.84);
    font-family: 'Consolas', 'Cascadia Mono', 'Microsoft YaHei UI', monospace;
    font-size: 12px;
    border: none;
    padding: 12px 14px;
    selection-background-color: rgba(255, 213, 79, 0.30);
    selection-color: #000000;
}
QPlainTextEdit#MqttLogPlainEdit:focus {
    outline: none;
}""",
            'scroll_area': """QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 6px;
    border-radius: 3px;
    margin: 2px 0;
}
QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.22);
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(255, 255, 255, 0.38);
}
QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical {
    height: 0;
    background: transparent;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}""",
        }
