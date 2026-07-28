"""浅色模式弹窗样式补丁（confirm / file / gateway / 详情 / 导入等）。"""

from __future__ import annotations

from typing import Dict

from utils.design_tokens import color, primary_rgba, radius, state_layer_hover, state_layer_pressed
from utils.surface_styles import flat_combo_stylesheet, flat_input_stylesheet


def _lt(name: str) -> str:
    return color(name, dark=False)


def _gw_form_bundle(arrow: str) -> Dict[str, str]:
    fg = _lt("foreground")
    muted = _lt("muted")
    elevated = _lt("surface-elevated")
    inset = _lt("surface-inset")
    primary = _lt("primary")
    primary_hover = _lt("primary-hover")
    on_primary = _lt("on-primary")
    border_subtle = _lt("border-subtle")
    hover = state_layer_hover(dark=False)
    state_layer_pressed(dark=False)
    sel_bg = _lt("selection-bg")

    r_sm = radius("sm")
    form_input = f"""QLineEdit {{
    background-color: {inset};
    color: {fg};
    border: 1px solid {border_subtle};
    border-radius: {r_sm}px;
    padding: 8px 10px;
    font-size: 13px;
    min-height: 20px;
    selection-background-color: {sel_bg};
}}
QLineEdit:hover {{
    background-color: {elevated};
    border-color: {primary};
}}
QLineEdit:focus {{
    border-color: {primary};
    background-color: {_lt("input-bg-focus")};
}}
QLineEdit::placeholder {{
    color: {muted};
}}"""

    return {
        "form_label": f"""color: {muted};
font-size: 13px;
background: transparent;
min-width: 88px;""",
        "form_input": form_input,
        "form_copyable": f"""#CopyableLineEdit {{
    background-color: {inset};
    border: 1px solid {border_subtle};
    border-radius: {r_sm}px;
    min-height: 36px;
}}
#CopyableLineEdit:hover {{
    background-color: {elevated};
    border-color: {primary};
}}""",
        "form_copyable_edit": f"""QLineEdit {{
    background: transparent;
    border: none;
    color: {fg};
    padding: 8px 10px;
    font-size: 13px;
    min-height: 20px;
    selection-background-color: {sel_bg};
}}""",
        "form_copyable_btn": f"""QPushButton#GatewaySnCopyButton {{
    background: transparent;
    border: none;
    border-left: 1px solid {border_subtle};
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    padding: 0;
    min-width: 28px;
    max-width: 28px;
    min-height: 36px;
}}
QPushButton#GatewaySnCopyButton:hover {{
    background-color: {hover};
}}
QPushButton#GatewaySnCopyButton:pressed {{
    background-color: {primary_rgba(0.14)};
}}""",
        "form_copyable_edit_btn": f"""QPushButton#GatewaySnEditButton {{
    background: transparent;
    border: none;
    border-left: 1px solid {border_subtle};
    padding: 0;
    min-width: 28px;
    max-width: 28px;
    min-height: 36px;
}}
QPushButton#GatewaySnEditButton:hover {{
    background-color: {hover};
}}
QPushButton#GatewaySnEditButton:pressed {{
    background-color: {primary_rgba(0.14)};
}}""",
        "form_combo": flat_combo_stylesheet(
            down_arrow_path=arrow,
            dark=False,
            font_size=13,
            padding="8px 32px 8px 10px",
            inset=True,
        ),
        "tab_active": f"""QPushButton {{
    background-color: {primary};
    color: {on_primary};
    border: none;
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: {_lt('secondary')};
}}""",
        "tab_inactive": f"""QPushButton {{
    background-color: {elevated};
    color: {muted};
    border: none;
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {inset};
    color: {fg};
}}""",
        "btn_link": f"""QPushButton {{
    background-color: {elevated};
    color: {muted};
    border: none;
    border-radius: 6px;
    font-size: 13px;
    font-weight: 500;
    padding: 0 14px;
}}
QPushButton:hover {{
    color: {primary_hover};
    background-color: {primary_rgba(0.08)};
}}""",
        "dialog_title": f"""color: {fg};
font-size: 18px;
font-weight: 600;
letter-spacing: 0.5px;
background: transparent;""",
        "result_panel": f"""QWidget#GatewayResultPanel {{
    background-color: {inset};
    border: none;
    border-radius: 6px;
}}""",
        "result_top_bar": f"""QWidget#GatewayResultTopBar {{
    background: transparent;
    border: none;
}}
QLabel#GatewaySyncLabel {{
    color: {muted};
    font-size: 13px;
    font-weight: 500;
    background: transparent;
}}
QLabel#GatewaySyncConfigLabel {{
    color: {muted};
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
    font-family: Consolas, 'Cascadia Mono', 'Microsoft YaHei UI', monospace;
    font-size: 13px;
    line-height: 1.5;
    selection-background-color: {sel_bg};
}}
QTextEdit#GatewayResultText QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px 0;
    border-radius: 3px;
}}
QTextEdit#GatewayResultText QScrollBar::handle:vertical {{
    background: rgba(0, 0, 0, 0.22);
    border-radius: 3px;
    min-height: 24px;
}}
QTextEdit#GatewayResultText QScrollBar::handle:vertical:hover {{
    background: rgba(0, 0, 0, 0.32);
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
    border-radius: 4px;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
}}
QPushButton#GatewayCloseBtn:hover {{
    background: {hover};
}}""",
        "sync_icon_btn": f"""QPushButton#GatewaySyncIconBtn {{
    background-color: {elevated};
    border: none;
    border-radius: 6px;
    padding: 4px;
}}
QPushButton#GatewaySyncIconBtn:hover {{
    background-color: {primary_rgba(0.12)};
}}
QPushButton#GatewaySyncIconBtn:pressed {{
    background-color: {primary_rgba(0.20)};
}}""",
        "sync_hint_icon": """QPushButton#GatewaySyncConfigHintIcon {
    background: transparent;
    color: rgba(180, 130, 0, 0.95);
    border: 1px solid rgba(180, 130, 0, 0.45);
    border-radius: 7px;
    font-size: 9px;
    font-weight: 600;
    padding: 0;
    min-width: 14px; max-width: 14px;
    min-height: 14px; max-height: 14px;
}
QPushButton#GatewaySyncConfigHintIcon:hover {
    background: rgba(180, 130, 0, 0.12);
    color: rgba(140, 100, 0, 1);
    border-color: rgba(180, 130, 0, 0.65);
}""",
    }


def apply_light_dialog_patches(light_palettes: dict, arrow_path: str) -> None:
    """为浅色 palette 写入弹窗完整可读样式。"""
    arrow = arrow_path.replace("\\", "/")
    gw = _gw_form_bundle(arrow)

    fg = _lt("foreground")
    muted = _lt("muted")
    elevated = _lt("surface-elevated")
    inset = _lt("surface-inset")
    primary = _lt("primary")
    primary_hover = _lt("primary-hover")
    on_primary = _lt("on-primary")
    border_subtle = _lt("border-subtle")
    state_layer_hover(dark=False)
    state_layer_pressed(dark=False)
    sel_bg = _lt("selection-bg")

    gateway = light_palettes.get("gateway_dialog")
    if gateway is not None:
        gateway.update(gw)

    for cat in ("model_import_dialog", "point_detail_dialog"):
        pal = light_palettes.get(cat)
        if pal is not None:
            pal.update(gw)

    model = light_palettes.get("model_import_dialog")
    if model is not None:
        model["form_section_card"] = """QFrame#ModelImportFormCard {
    background: transparent;
    border: none;
    border-radius: 0px;
}"""
        model["form_hint"] = f"""color: {muted};
font-size: 12px;
background: transparent;
padding: 0 0 8px 0;"""
        model["action_separator"] = """QFrame#ModelImportActionSeparator {
    background: transparent;
    border: none;
    max-height: 0px;
    min-height: 0px;
}"""

    detail_extra = {
        "dialog": "QDialog { background-color: transparent; border: none; }",
        "title": f"""color: {fg};
font-size: 16px;
font-weight: 600;
background: transparent;""",
        "content_panel": f"""QWidget#content_widget {{
    background-color: {inset};
    border: none;
    border-radius: 10px;
}}""",
        "scroll_area": """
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
                background: rgba(0, 0, 0, 0.22);
                border-radius: 4px;
                min-height: 30px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(0, 0, 0, 0.32);
            }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0;
            }
        """,
        "info_value": f"""color: {fg};
font-size: 13px;
font-family: Consolas, 'Cascadia Mono', 'Microsoft YaHei UI', sans-serif;
background: transparent;""",
        "sync_row": f"""QWidget#PointDetailSyncRow {{
    background: {inset};
    border: none;
    border-radius: 6px;
}}""",
        "action_separator": """QFrame#PointDetailActionSeparator {
    background: transparent;
    border: none;
    max-height: 0px;
    min-height: 0px;
}""",
        "btn_edit": f"""QPushButton {{
    background-color: {primary_rgba(0.10)};
    color: {primary_hover};
    border: none;
    border-radius: 8px;
    padding: 9px 20px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: {primary_rgba(0.18)};
}}""",
    }

    for cat in ("point_detail_dialog",):
        pal = light_palettes.get(cat)
        if pal is not None:
            pal.update(detail_extra)

    point = light_palettes.get("point_detail_dialog")
    if point is not None:
        point["service_selector_shell"] = f"""QFrame#serviceInputComboShell {{
    background: {inset};
    border: none;
    border-radius: 6px;
    min-height: 32px;
    max-height: 32px;
}}
QFrame#serviceInputComboShell:hover {{
    background: {elevated};
}}
QFrame#serviceInputComboShell:focus {{
    background: {_lt('focus-ring-bg')};
}}
QFrame#serviceInputComboShell QLineEdit#serviceInputLine {{
    border: none !important;
    outline: none;
    background: transparent !important;
    color: {fg};
    padding: 2px 4px 2px 10px !important;
    min-height: 20px;
    font-size: 13px;
    selection-background-color: {sel_bg};
}}
QFrame#serviceInputComboShell QToolButton#serviceInputChevron {{
    border: none;
    border-left: 1px solid {border_subtle};
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    background: transparent;
    color: {muted};
    min-width: 28px;
    max-width: 28px;
}}"""

    confirm = light_palettes.get("confirm_dialog")
    if confirm is not None:
        confirm["dialog"] = f"""QDialog {{
    background: transparent;
    border: none;
    border-radius: {radius("lg")}px;
}}"""
        confirm["title"] = f"color: {fg}; font-size: 16px; font-weight: bold; background: transparent;"
        confirm["message"] = f"""color: {muted};
    font-size: 14px;
    background: transparent;
    border: none;
    padding: 6px 4px;"""
        r_md = radius("md")
        destructive = _lt("destructive")
        on_primary = _lt("on-primary")
        confirm["cancel_button"] = f"""QPushButton {{
    background: {elevated};
    color: {muted};
    border: none;
    border-radius: {r_md}px;
    padding: 8px 18px;
    font-size: 14px;
}}
QPushButton:hover {{
    background: {inset};
    color: {fg};
}}"""
        confirm["confirm_button"] = f"""QPushButton {{
    background: {destructive};
    color: {on_primary};
    border: none;
    border-radius: {r_md}px;
    padding: 8px 18px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: #B91C1C;
}}"""

    file_dlg = light_palettes.get("file_dialog")
    if file_dlg is not None:
        file_dlg["dialog"] = f"""QDialog {{
    background: transparent;
    border: none;
    border-radius: {radius("lg")}px;
}}"""
        file_dlg["title"] = f"color: {fg}; font-size: 16px; font-weight: bold; background: transparent;"
        file_dlg["label"] = f"color: {muted}; font-size: 14px; background: transparent;"
        file_dlg["input"] = flat_input_stylesheet(dark=False, inset=True).replace(
            "font-size: 14px", "font-size: 14px"
        ).replace("padding: 8px 10px", "padding: 6px 8px").replace(
            "border-radius: 6px", "border-radius: 4px"
        ) + "\n" + flat_combo_stylesheet(
            down_arrow_path=arrow,
            dark=False,
            font_size=14,
            padding="6px 32px 6px 8px",
            inset=True,
        ).replace("border-radius: 6px", "border-radius: 4px")

    window = light_palettes.get("window")
    if window is not None:
        r_lg = radius("lg")
        # 底板由 paintEvent 绘制；QSS 保持透明以露出圆角外蒙版
        window["gateway_container"] = (
            f"QDialog {{"
            f" background-color: transparent;"
            f" border: none;"
            f" border-radius: {r_lg}px;"
            f" }}"
        )
        window["model_import_dialog"] = (
            f"QDialog {{ background-color: transparent; border: none; "
            f"border-radius: {r_lg}px; }}"
        )
        window["detail_dialog"] = (
            f"QDialog {{ background-color: transparent; color: {fg}; "
            f"border: none; border-radius: {r_lg}px; }}"
        )
        window["subscribe_settings_dialog"] = (
            f"QDialog {{ background-color: transparent; border: none; "
            f"border-radius: {r_lg}px; }}"
        )

    sub = light_palettes.get("subscribe_settings_dialog")
    if sub is not None:
        sub.update({
            "dialog": f"""QDialog {{
    background: transparent;
    color: {fg};
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QWidget {{
    background: transparent;
}}""",
            "form_label": f"""color: {muted};
font-size: 13px;
background: transparent;""",
            "section_title": f"""font-size: 15px;
font-weight: 600;
color: {fg};
padding: 0 0 0 11px;
margin: 0;
border: none;
border-left: 3px solid {primary};
background: transparent;""",
            "hint_icon": """QPushButton#SubscribeWriteMapHintIcon {
    background: transparent;
    color: rgba(180, 130, 0, 0.95);
    border: 1px solid rgba(180, 130, 0, 0.45);
    border-radius: 7px;
    font-size: 9px;
    font-weight: 600;
    padding: 0;
    min-width: 14px; max-width: 14px;
    min-height: 14px; max-height: 14px;
}
QPushButton#SubscribeWriteMapHintIcon:hover {
    background: rgba(180, 130, 0, 0.12);
    color: rgba(140, 100, 0, 1);
    border-color: rgba(180, 130, 0, 0.65);
}""",
            "write_map_input": f"""QLineEdit#SubscribeWriteMapInput {{
    background: transparent;
    color: {fg};
    border: none;
    border-radius: 0px;
    padding: 9px 11px;
    font-size: 13px;
    selection-background-color: {sel_bg};
    selection-color: {fg};
}}
QLineEdit#SubscribeWriteMapInput:focus {{
    border: none;
    background: {_lt('focus-ring-bg')};
}}""",
            "write_map_pair": f"""QFrame#SubscribeWriteMapPair {{
    background: {inset};
    border: none;
    border-radius: 8px;
}}""",
            "write_map_sep": f"""background: {border_subtle};
border: none;
max-width: 1px;""",
            "write_map_arrow": f"""color: {primary_rgba(0.75)};
font-size: 15px;
font-weight: 600;
letter-spacing: 1px;
padding: 0 4px;
min-width: 22px;
background: transparent;""",
            "write_map_add_btn": f"""QPushButton {{
    background: {primary_rgba(0.10)};
    color: {primary_hover};
    border: none;
    border-radius: 8px;
    font-size: 20px;
    font-weight: 600;
    padding: 0;
}}
QPushButton:hover {{
    background: {primary_rgba(0.18)};
}}
QPushButton:pressed {{
    background: {primary_rgba(0.26)};
}}
QPushButton:disabled {{
    color: {muted};
    background: {elevated};
}}""",
            "write_map_remove_btn": f"""QPushButton {{
    background: rgba(220, 38, 38, 0.08);
    color: {_lt("destructive")};
    border: none;
    border-radius: {radius("md")}px;
    font-size: 20px;
    font-weight: 600;
    padding: 0;
}}
QPushButton:hover {{
    background: rgba(220, 38, 38, 0.14);
}}
QPushButton:pressed {{
    background: rgba(220, 38, 38, 0.22);
}}
QPushButton:disabled {{
    color: {muted};
    background: {elevated};
}}""",
            "tip_type_selected": f"""QPushButton {{
    background: {primary};
    color: {on_primary};
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: {_lt('secondary')};
}}
QPushButton:pressed {{
    background: {primary_hover};
}}""",
            "tip_type_unselected": f"""QPushButton {{
    background: {elevated};
    color: {muted};
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: {inset};
    color: {fg};
}}""",
            "divider": """QFrame#SubscribeSettingsDivider {
    background: transparent;
    border: none;
    max-height: 0px;
    min-height: 0px;
}""",
        })
