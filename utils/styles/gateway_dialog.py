"""QSS styles: gateway_dialog."""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    return {
            'form_label': """color: rgba(255, 255, 255, 0.78);
font-size: 13px;
background: transparent;
min-width: 88px;""",
            'form_input': """QLineEdit {
    background-color: rgba(26, 28, 31, 0.95);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.22);
    border-radius: 6px;
    padding: 8px 10px;
    font-size: 13px;
    min-height: 20px;
    selection-background-color: rgba(13, 148, 136, 0.35);
}
QLineEdit:hover {
    border-color: rgba(255, 255, 255, 0.32);
}
QLineEdit:focus {
    border-color: #0D9488;
}""",
            'form_copyable': """#CopyableLineEdit {
    background-color: rgba(26, 28, 31, 0.95);
    border: 1px solid rgba(255, 255, 255, 0.22);
    border-radius: 6px;
    min-height: 36px;
}
#CopyableLineEdit:hover {
    border-color: rgba(255, 255, 255, 0.32);
}""",
            'form_copyable_edit': """QLineEdit {
    background: transparent;
    border: none;
    color: rgba(255, 255, 255, 0.92);
    padding: 8px 10px;
    font-size: 13px;
    min-height: 20px;
    selection-background-color: rgba(13, 148, 136, 0.35);
}""",
            'form_copyable_btn': """QPushButton#GatewaySnCopyButton {
    background: transparent;
    border: none;
    border-left: 1px solid rgba(255, 255, 255, 0.12);
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    padding: 0;
    min-width: 28px;
    max-width: 28px;
    min-height: 36px;
}
QPushButton#GatewaySnCopyButton:hover {
    background-color: rgba(255, 255, 255, 0.06);
}
QPushButton#GatewaySnCopyButton:pressed {
    background-color: rgba(13, 148, 136, 0.15);
}""",
            'form_combo': """QComboBox {
    background-color: rgba(26, 28, 31, 0.95);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.22);
    border-radius: 6px;
    padding: 8px 32px 8px 10px;
    font-size: 13px;
    min-height: 20px;
}
QComboBox:hover {
    border-color: rgba(255, 255, 255, 0.32);
}
QComboBox:focus {
    border-color: #0D9488;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    border-left: 1px solid rgba(255, 255, 255, 0.12);
    width: 28px;
    background: transparent;
}
QComboBox::down-arrow {
    image: url(%s);
    width: 12px;
    height: 12px;
}
QComboBox QAbstractItemView {
    background-color: rgba(34, 36, 39, 0.98);
    color: rgba(255, 255, 255, 0.9);
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 6px;
    selection-background-color: rgba(13, 148, 136, 0.45);
}""" % down_arrow_path.replace('\\', '/'),
            'tab_active': """QPushButton {
    background-color: #0D9488;
    color: #ffffff;
    border: none;
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #14B8A6;
}""",
            'tab_inactive': """QPushButton {
    background-color: rgba(255, 255, 255, 0.08);
    color: rgba(255, 255, 255, 0.75);
    border: 1px solid rgba(255, 255, 255, 0.12);
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: rgba(255, 255, 255, 0.14);
    color: rgba(255, 255, 255, 0.9);
}""",
            'btn_link': """QPushButton {
    background-color: transparent;
    color: rgba(255, 255, 255, 0.85);
    border: 1px solid rgba(255, 255, 255, 0.2);
    border-radius: 6px;
    font-size: 13px;
    font-weight: 500;
    padding: 0 14px;
}
QPushButton:hover {
    color: #0D9488;
    border-color: rgba(13, 148, 136, 0.55);
    background-color: rgba(13, 148, 136, 0.08);
}""",
            'result_top_bar': """QWidget#GatewayResultTopBar {
    background: transparent;
    border: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.1);
}
QLabel#GatewaySyncLabel {
    color: rgba(255, 255, 255, 0.88);
    font-size: 13px;
    font-weight: 500;
    background: transparent;
}
QLabel#GatewaySyncConfigLabel {
    color: rgba(255, 255, 255, 0.88);
    font-size: 13px;
    font-weight: 500;
    background: transparent;
    padding-right: 4px;
}""",
            'result_text': """QTextEdit#GatewayResultText {
    background-color: transparent;
    color: rgba(255, 255, 255, 0.92);
    border: none;
    padding: 12px 14px;
    font-family: Consolas, 'Cascadia Mono', 'Microsoft YaHei UI', monospace;
    font-size: 13px;
    line-height: 1.5;
    selection-background-color: rgba(13, 148, 136, 0.35);
}
QTextEdit#GatewayResultText QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 2px 0;
    border-radius: 3px;
}
QTextEdit#GatewayResultText QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.22);
    border-radius: 3px;
    min-height: 24px;
}
QTextEdit#GatewayResultText QScrollBar::handle:vertical:hover {
    background: rgba(255, 255, 255, 0.32);
}
QTextEdit#GatewayResultText QScrollBar::add-line:vertical,
QTextEdit#GatewayResultText QScrollBar::sub-line:vertical {
    height: 0;
    background: transparent;
}
QTextEdit#GatewayResultText QScrollBar::add-page:vertical,
QTextEdit#GatewayResultText QScrollBar::sub-page:vertical {
    background: transparent;
}""",
            'close_button': """QPushButton#GatewayCloseBtn {
    background: transparent;
    border: none;
    padding: 4px;
    border-radius: 4px;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
}
QPushButton#GatewayCloseBtn:hover {
    background: rgba(255, 255, 255, 0.1);
}""",
            'sync_icon_btn': """QPushButton#GatewaySyncIconBtn {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 6px;
    padding: 4px;
}
QPushButton#GatewaySyncIconBtn:hover {
    background-color: rgba(13, 148, 136, 0.15);
    border-color: rgba(13, 148, 136, 0.45);
}
QPushButton#GatewaySyncIconBtn:pressed {
    background-color: rgba(13, 148, 136, 0.25);
}""",
            'dialog_title': """color: rgba(255, 255, 255, 0.95);
font-size: 18px;
font-weight: 600;
letter-spacing: 0.5px;
background: transparent;""",
            'result_panel': """QWidget#GatewayResultPanel {
    background-color: transparent;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 6px;
}""",
            'sync_hint_icon': """QPushButton#GatewaySyncConfigHintIcon {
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
QPushButton#GatewaySyncConfigHintIcon:hover {
    background: rgba(245, 197, 24, 0.14);
    color: rgba(255, 214, 102, 1);
    border-color: rgba(245, 197, 24, 0.75);
}""",
        }
