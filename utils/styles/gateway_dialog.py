"""QSS styles: gateway_dialog — 暗色基线（浅色由 dialog_light_styles 覆盖）。"""

from __future__ import annotations

from utils.design_tokens import color, font_stack, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    _ = calendar_path
    arrow = down_arrow_path.replace("\\", "/")
    fg = color("foreground", dark=True)
    muted = color("muted", dark=True)
    primary = color("primary", dark=True)
    primary_hover = color("primary-hover", dark=True)
    on_primary = color("on-primary", dark=True)
    inset = color("surface-inset", dark=True)
    elevated = color("surface-elevated", dark=True)
    sel = color("selection-bg", dark=True)
    r_sm = radius("sm")
    r_xs = radius("xs")
    r_md = radius("md")
    border = "rgba(255, 255, 255, 0.22)"
    border_soft = "rgba(255, 255, 255, 0.12)"
    return {
        "form_label": f"""color: {muted};
font-size: 13px;
background: transparent;
min-width: 88px;
font-family: {font_stack('ui')};""",
        "form_input": f"""QLineEdit {{
    background-color: {inset};
    color: {fg};
    border: 1px solid {border};
    border-radius: {r_sm}px;
    padding: 8px 10px;
    font-size: 13px;
    min-height: 20px;
    selection-background-color: {sel};
    font-family: {font_stack('ui')};
}}
QLineEdit:hover {{
    border-color: rgba(255, 255, 255, 0.32);
}}
QLineEdit:focus {{
    border-color: {primary};
}}""",
        "form_copyable": f"""#CopyableLineEdit {{
    background-color: {inset};
    border: 1px solid {border};
    border-radius: {r_sm}px;
    min-height: 36px;
}}
#CopyableLineEdit:hover {{
    border-color: rgba(255, 255, 255, 0.32);
}}""",
        "form_copyable_edit": f"""QLineEdit {{
    background: transparent;
    border: none;
    color: {fg};
    padding: 8px 10px;
    font-size: 13px;
    min-height: 20px;
    selection-background-color: {sel};
}}""",
        "form_copyable_btn": f"""QPushButton#GatewaySnCopyButton {{
    background: transparent;
    border: none;
    border-left: 1px solid {border_soft};
    border-top-right-radius: {r_sm}px;
    border-bottom-right-radius: {r_sm}px;
    padding: 0;
    min-width: 28px;
    max-width: 28px;
    min-height: 36px;
}}
QPushButton#GatewaySnCopyButton:hover {{
    background-color: rgba(255, 255, 255, 0.06);
}}
QPushButton#GatewaySnCopyButton:pressed {{
    background-color: rgba(13, 148, 136, 0.15);
}}""",
        "form_copyable_edit_btn": f"""QPushButton#GatewaySnEditButton {{
    background: transparent;
    border: none;
    border-left: 1px solid {border_soft};
    padding: 0;
    min-width: 28px;
    max-width: 28px;
    min-height: 36px;
}}
QPushButton#GatewaySnEditButton:hover {{
    background-color: rgba(255, 255, 255, 0.06);
}}
QPushButton#GatewaySnEditButton:pressed {{
    background-color: rgba(13, 148, 136, 0.15);
}}""",
        "form_combo": f"""QComboBox {{
    background-color: {inset};
    color: {fg};
    border: 1px solid {border};
    border-radius: {r_sm}px;
    padding: 8px 32px 8px 10px;
    font-size: 13px;
    min-height: 20px;
    font-family: {font_stack('ui')};
}}
QComboBox:hover {{
    border-color: rgba(255, 255, 255, 0.32);
}}
QComboBox:focus {{
    border-color: {primary};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    border-left: 1px solid {border_soft};
    width: 28px;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url({arrow});
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background-color: {elevated};
    color: {fg};
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: {r_sm}px;
    selection-background-color: {sel};
    selection-color: {fg};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    padding: 6px 10px;
    min-height: 22px;
    border-radius: {r_xs}px;
    color: {fg};
}}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{
    background-color: {sel};
    color: {fg};
}}""",
        "tab_active": f"""QPushButton {{
    background-color: {primary};
    color: {on_primary};
    border: none;
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: {primary_hover};
}}""",
        "tab_inactive": """QPushButton {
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
        "btn_link": f"""QPushButton {{
    background-color: transparent;
    color: rgba(255, 255, 255, 0.85);
    border: 1px solid rgba(255, 255, 255, 0.2);
    border-radius: {r_sm}px;
    font-size: 13px;
    font-weight: 500;
    padding: 0 14px;
}}
QPushButton:hover {{
    color: {primary};
    border-color: rgba(13, 148, 136, 0.55);
    background-color: rgba(13, 148, 136, 0.08);
}}""",
        "result_top_bar": f"""QWidget#GatewayResultTopBar {{
    background: transparent;
    border: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.1);
}}
QLabel#GatewaySyncLabel {{
    color: {fg};
    font-size: 13px;
    font-weight: 500;
    background: transparent;
}}
QLabel#GatewaySyncConfigLabel {{
    color: {fg};
    font-size: 13px;
    font-weight: 500;
    background: transparent;
    padding-right: 4px;
}}""",
        "result_text": f"""QTextEdit#GatewayResultText {{
    background-color: transparent;
    color: {fg};
    border: none;
    padding: 12px 14px;
    font-family: {font_stack('mono')};
    font-size: 13px;
    line-height: 1.5;
    selection-background-color: {sel};
}}
QTextEdit#GatewayResultText QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px 0;
    border-radius: 3px;
}}
QTextEdit#GatewayResultText QScrollBar::handle:vertical {{
    background: rgba(255, 255, 255, 0.22);
    border-radius: 3px;
    min-height: 24px;
}}
QTextEdit#GatewayResultText QScrollBar::handle:vertical:hover {{
    background: rgba(255, 255, 255, 0.32);
}}
QTextEdit#GatewayResultText QScrollBar::add-line:vertical,
QTextEdit#GatewayResultText QScrollBar::sub-line:vertical {{
    height: 0;
    background: transparent;
}}
QTextEdit#GatewayResultText QScrollBar::add-page:vertical,
QTextEdit#GatewayResultText QScrollBar::sub-page:vertical {{
    background: transparent;
}}""",
        "close_button": f"""QPushButton#GatewayCloseBtn {{
    background: transparent;
    border: none;
    padding: 0;
    margin: 0;
    text-align: center;
    border-radius: {r_xs}px;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
}}
QPushButton#GatewayCloseBtn:hover {{
    background: rgba(255, 255, 255, 0.1);
}}""",
        "sync_icon_btn": f"""QPushButton#GatewaySyncIconBtn {{
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid {border_soft};
    border-radius: {r_sm}px;
    padding: 4px;
}}
QPushButton#GatewaySyncIconBtn:hover {{
    background-color: rgba(13, 148, 136, 0.15);
    border-color: rgba(13, 148, 136, 0.45);
}}
QPushButton#GatewaySyncIconBtn:pressed {{
    background-color: rgba(13, 148, 136, 0.25);
}}""",
        "dialog_title": f"""color: {fg};
font-size: 18px;
font-weight: 600;
letter-spacing: 0.5px;
background: transparent;
font-family: {font_stack('ui')};""",
        "result_panel": f"""QWidget#GatewayResultPanel {{
    background-color: transparent;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: {r_sm}px;
}}""",
        "sync_hint_icon": f"""QPushButton#GatewaySyncConfigHintIcon {{
    background: transparent;
    color: {color('accent', dark=True)};
    border: 1px solid rgba(234, 88, 12, 0.5);
    border-radius: {r_md - 1}px;
    font-size: 9px;
    font-weight: 600;
    padding: 0;
    min-width: 14px; max-width: 14px;
    min-height: 14px; max-height: 14px;
}}
QPushButton#GatewaySyncConfigHintIcon:hover {{
    background: rgba(234, 88, 12, 0.14);
    border-color: rgba(234, 88, 12, 0.75);
}}""",
    }
