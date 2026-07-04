"""深/浅主题玻璃风格补丁（按样式分类写入 palette）。"""

from __future__ import annotations

from utils.glass_styles import (
    glass_border,
    glass_border_outer,
    glass_canvas_background,
    glass_combo_stylesheet,
    glass_fill,
    glass_form_fields_stylesheet,
    glass_frame_stylesheet,
    glass_highlight_border,
    glass_input_stylesheet,
    glass_inset_background,
    glass_line_edit_stylesheet,
    glass_panel_stylesheet,
)
from utils.styles.qss_fragments import down_arrow_from_styles

_DIALOG_CATEGORIES = frozenset({
    "confirm_dialog",
    "app_dialog",
    "file_dialog",
    "point_detail_dialog",
    "service_detail_dialog",
    "subscribe_settings_dialog",
    "gateway_dialog",
    "model_import_dialog",
    "mqtt_message_popup",
})


def apply_glass_for_category(styles: dict, category: str, *, dark: bool) -> None:
    """为单个样式分类 dict 注入玻璃风格（扁平商业化主题下为 no-op）。"""
    return
    if category == "window":
        _patch_window_glass(styles, dark=dark)
    elif category == "mqtt_page":
        _patch_mqtt_glass(styles, dark=dark)
    elif category == "publish_control":
        _patch_publish_glass(styles, dark=dark)
    elif category == "file_list":
        _patch_file_list_glass(styles, dark=dark)
    elif category == "tab":
        _patch_tab_glass(styles, dark=dark)
    elif category == "dropdown":
        _patch_dropdown_glass(styles, dark=dark)
    elif category == "button":
        _patch_button_glass(styles, dark=dark)
    elif category == "form":
        _patch_form_glass(styles, dark=dark)
    elif category in _DIALOG_CATEGORIES:
        _patch_dialog_glass(styles, dark=dark)
        if category == "gateway_dialog":
            _patch_gateway_form_glass(styles, dark=dark)
        elif category == "file_dialog":
            _patch_file_dialog_form_glass(styles, dark=dark)
        elif category == "confirm_dialog":
            _patch_confirm_dialog_buttons(styles, dark=dark)
        elif category == "subscribe_settings_dialog":
            _patch_subscribe_settings_glass(styles, dark=dark)
        elif category == "mqtt_message_popup":
            _patch_mqtt_message_popup_glass(styles, dark=dark)
        elif category in ("point_detail_dialog", "service_detail_dialog"):
            _patch_point_detail_glass(styles, dark=dark)
    elif category == "scrollbar":
        _patch_scrollbar_glass(styles, dark=dark)


_down_arrow_from_styles = down_arrow_from_styles


def _patch_window_glass(styles: dict, *, dark: bool) -> None:
    canvas = glass_canvas_background(dark=dark)
    styles["main_window"] = f"background: {canvas}; border-radius: 10px;"
    if dark:
        from utils.dark_theme_tokens import SURFACE_INSET

        styles["left_container"] = f"background: {SURFACE_INSET}; border: none;"
        styles["right_container"] = "background: rgba(255, 255, 255, 0.05);"
        styles["sidebar"] = (
            f"background: {SURFACE_INSET};"
            " border: none;"
        )
        canvas = glass_canvas_background(dark=True)
        outer = glass_border_outer(dark=True)
        for key in (
            "gateway_container",
            "model_import_dialog",
            "subscribe_settings_dialog",
        ):
            if key in styles:
                styles[key] = (
                    f"QDialog {{ background: {canvas}; "
                    f"border: 1px solid {outer}; border-radius: 12px; }}"
                )
    else:
        styles["left_container"] = """background: rgba(255, 255, 255, 0.30);
border-right: 1px solid rgba(255, 255, 255, 0.55);"""
        styles["right_container"] = "background: rgba(255, 255, 255, 0.42);"
        styles["sidebar"] = (
            f"background: {glass_fill(strong=False, dark=False)};"
            f" border-right: 1px solid {glass_border(dark=False)};"
        )


def _patch_mqtt_glass(styles: dict, *, dark: bool) -> None:
    styles["section_card"] = glass_frame_stylesheet(
        object_name="MqttConfigSection", radius=16, strong=True, dark=dark
    )
    styles["mqtt_form_input"] = glass_input_stylesheet(radius=10, dark=dark)
    arrow = _down_arrow_from_styles(styles, "mqtt_form_combo")
    if arrow:
        styles["mqtt_form_combo"] = glass_combo_stylesheet(
            down_arrow_path=arrow, radius=10, dark=dark
        )
    styles["page"] = "background: transparent;"
    styles["right_content_container"] = "background: transparent;"
    styles["left_title_container"] = (
        f"background: {glass_fill(strong=True, dark=dark)};\n"
        "border-top-left-radius: 4px;"
    )
    if dark:
        # 与 MQTT 主内容区一致：画布透出，仅顶部分隔线区分日志区
        styles["log_toolbar"] = """QWidget#MqttLogToolbar {
    background: transparent;
    border: none;
}"""
        styles["log_container"] = """QWidget#MqttLogContainer {
    background: transparent;
    border: none;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 0px;
}"""
        styles["scroll_area"] = """QScrollArea {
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
}"""
    else:
        styles["log_toolbar"] = glass_panel_stylesheet(
            radius=0,
            dark=dark,
            strong=False,
            extra=(
                "border: none; border-top: 1px solid rgba(255,255,255,0.65); "
                "background: rgba(255,255,255,0.48);"
            ),
        )
        styles["log_container"] = glass_panel_stylesheet(
            radius=12,
            dark=dark,
            strong=False,
            extra="border: none; background: rgba(255,255,255,0.50);",
        )


def _patch_publish_glass(styles: dict, *, dark: bool) -> None:
    styles["background_blur"] = glass_panel_stylesheet(radius=14, strong=True, dark=dark)
    styles["field_input"] = glass_line_edit_stylesheet(radius=8, dark=dark)
    if dark:
        styles["field_input_disabled"] = """background: rgba(0, 0, 0, 0.24);
color: rgba(255, 255, 255, 0.45);
border: 1px solid rgba(255, 255, 255, 0.08);
border-radius: 8px;
padding: 5px;"""
        styles["edit_cancel_btn"] = """QPushButton {
    background-color: rgba(0, 0, 0, 0.28);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-top: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 8px;
    font-size: 14px;
    font-weight: 500;
    padding: 0px 12px;
    margin: 0px;
    min-height: 36px;
    max-height: 36px;
    height: 36px;
}
QPushButton:hover {
    background-color: rgba(0, 0, 0, 0.34);
    border-color: rgba(255, 255, 255, 0.22);
    color: #ffffff;
}
QPushButton:pressed {
    background-color: rgba(0, 0, 0, 0.40);
}
QPushButton:focus, QPushButton:focus-visible {
    outline: none;
    border: 1px solid rgba(13, 148, 136, 0.45);
}"""
        styles["edit_save_btn"] = """QPushButton {
    background: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 600;
    padding: 0px 12px;
    margin: 0px;
    min-height: 36px;
    max-height: 36px;
    height: 36px;
}
QPushButton:hover {
    background: #14B8A6;
}
QPushButton:pressed {
    background: #0F766E;
}
QPushButton:disabled {
    background: rgba(0, 0, 0, 0.24);
    color: rgba(255, 255, 255, 0.38);
    border: 1px solid rgba(255, 255, 255, 0.08);
}
QPushButton:focus {
    outline: none;
}"""
    else:
        styles["field_input"] = glass_line_edit_stylesheet(radius=8, dark=False)
        styles["field_input_disabled"] = """background: rgba(255, 255, 255, 0.35);
color: rgba(0, 0, 0, 0.38);
border: 1px solid rgba(0, 0, 0, 0.08);
border-radius: 8px;
padding: 5px;"""
        styles["edit_cancel_btn"] = """QPushButton {
    background-color: rgba(255, 255, 255, 0.55);
    color: #262626;
    border: 1px solid rgba(0, 0, 0, 0.12);
    border-top: 1px solid rgba(255, 255, 255, 0.85);
    border-radius: 8px;
    font-size: 14px;
    font-weight: 500;
    padding: 0px 12px;
    margin: 0px;
    min-height: 36px;
    max-height: 36px;
    height: 36px;
}
QPushButton:hover {
    background-color: rgba(255, 255, 255, 0.78);
    border-color: rgba(0, 0, 0, 0.18);
    color: #1a1a1a;
}
QPushButton:pressed {
    background-color: rgba(0, 0, 0, 0.08);
}
QPushButton:focus, QPushButton:focus-visible {
    outline: none;
    border: 1px solid rgba(13, 148, 136, 0.45);
}"""
        styles["edit_save_btn"] = """QPushButton {
    background: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 600;
    padding: 0px 12px;
    margin: 0px;
    min-height: 36px;
    max-height: 36px;
    height: 36px;
}
QPushButton:hover {
    background: #14B8A6;
}
QPushButton:pressed {
    background: #0F766E;
}
QPushButton:disabled {
    background: rgba(0, 0, 0, 0.08);
    color: rgba(0, 0, 0, 0.38);
    border: 1px solid rgba(0, 0, 0, 0.08);
}
QPushButton:focus {
    outline: none;
}"""


def _patch_file_list_glass(styles: dict, *, dark: bool) -> None:
    styles["background_blur"] = glass_panel_stylesheet(
        radius=12, strong=not dark, dark=dark
    )


def _patch_tab_glass(styles: dict, *, dark: bool) -> None:
    if dark:
        styles["top_container"] = """background: rgba(255, 255, 255, 0.04);
border: none;"""
        styles["normal"] = """background: transparent;
border: none;
border-radius: 8px 8px 0px 0px;"""
        styles["active"] = """background: rgba(255, 255, 255, 0.16);
border: none;
border-top: 1px solid rgba(255, 255, 255, 0.22);
border-radius: 8px 8px 0px 0px;"""
        styles["label_active"] = """background: transparent;
border: none;
color: rgba(255, 255, 255, 0.98);
font-size: 14px;
font-weight: 700;"""
        styles["label_inactive"] = """background: transparent;
border: none;
color: rgba(255, 255, 255, 0.40);
font-size: 14px;
font-weight: 500;"""
    else:
        styles["top_container"] = """background: rgba(255, 255, 255, 0.22);
border: none;"""
        styles["normal"] = """background: rgba(255, 255, 255, 0.40);
border: 1px solid rgba(255, 255, 255, 0.38);
border-radius: 8px 8px 0px 0px;"""
        styles["active"] = """background: rgba(255, 255, 255, 0.96);
border: 1px solid rgba(255, 255, 255, 0.98);
border-top: 1px solid rgba(255, 255, 255, 1.0);
border-radius: 8px 8px 0px 0px;"""
        styles["label_active"] = """background: transparent;
border: none;
color: #0a0a0a;
font-size: 14px;
font-weight: 700;"""
        styles["label_inactive"] = """background: transparent;
border: none;
color: #909090;
font-size: 14px;
font-weight: 500;"""


def _patch_dialog_glass(styles: dict, *, dark: bool) -> None:
    if "dialog" not in styles:
        return
    canvas = glass_canvas_background(dark=dark)
    outer = glass_border_outer(dark=dark)
    dialog = styles["dialog"]
    for old in (
        "background: #222427;",
        "background-color: #222427;",
        "background: #222222;",
        "background-color: #222222;",
        "background-color: #121316;",
        "background: #ffffff;",
        "background-color: #ffffff;",
        "background: #000000;",
        "background-color: #000000;",
    ):
        dialog = dialog.replace(old, f"background: {canvas};")
    dialog = dialog.replace("border: 1px solid #333;", f"border: 1px solid {outer};")
    if "border-radius: 8px" in dialog and dark:
        dialog = dialog.replace("border-radius: 8px", "border-radius: 12px", 1)
    elif "border-radius" not in dialog and "QDialog {" in dialog:
        dialog = dialog.replace(
            "QDialog {",
            f"QDialog {{ border: 1px solid {outer}; border-radius: 12px;",
            1,
        )
    styles["dialog"] = dialog


def _patch_mqtt_message_popup_glass(styles: dict, *, dark: bool) -> None:
    """MQTT 订阅消息弹窗：玻璃画布 + 主题化文字，替换纯黑底。"""
    canvas = glass_canvas_background(dark=dark)
    outer = glass_border_outer(dark=dark)
    header = glass_fill(strong=True, dark=dark)
    border = glass_border(dark=dark)
    inset = glass_inset_background(dark=dark)
    text = "rgba(255, 255, 255, 0.92)" if dark else "#262626"
    muted = "rgba(255, 255, 255, 0.55)" if dark else "#757575"
    faint = "rgba(255, 255, 255, 0.42)" if dark else "#909090"
    close_hover = "rgba(255, 255, 255, 0.10)" if dark else "rgba(0, 0, 0, 0.08)"

    styles["dialog"] = f"""QDialog {{
    background: {canvas};
    border: 1px solid {outer};
    border-radius: 12px;
}}"""
    styles["custom_title_bar"] = f"""background: {header};
padding: 10px 15px;
border-top-left-radius: 12px;
border-top-right-radius: 12px;
border-bottom: 1px solid {border};"""
    styles["custom_title_label"] = f"""color: {text};
font-size: 14px;
font-weight: bold;
background: transparent;"""
    styles["custom_close_button"] = f"""QPushButton {{
background: transparent;
color: {muted};
border: none;
font-size: 16px;
padding: 2px 8px;
border-radius: 4px;
}}
QPushButton:hover {{
background: {close_hover};
color: {text};
}}
QPushButton:pressed {{
background: rgba(255, 255, 255, 0.18);
color: #ffffff;
}}"""
    styles["title"] = f"""color: {text};
font-size: 16px;
font-weight: bold;
background: transparent;
padding: 0;
border-radius: 0;"""
    styles["title_bar"] = f"""background: transparent;
padding: 8px 0;
border-bottom: 1px solid {border};"""
    styles["content_area"] = f"""background: {inset};
border-radius: 8px;
padding: 10px;"""
    styles["message"] = f"""color: {text};
font-size: 14px;
background: transparent;
padding: 8px;
border-radius: 4px;"""
    styles["meta_info"] = f"color: {muted}; font-size: 12px; background: transparent;"
    styles["countdown"] = f"color: {faint}; font-size: 12px; background: transparent;"


def _patch_subscribe_settings_glass(styles: dict, *, dark: bool) -> None:
    """订阅设置对话框内嵌控件：玻璃 inset，替换硬编码 #262626 / #333。"""
    inset = glass_inset_background(dark=dark)
    border = glass_border(dark=dark)
    hover_inset = glass_fill(strong=False, dark=dark)
    disabled_bg = "rgba(0, 0, 0, 0.18)" if dark else "rgba(0, 0, 0, 0.05)"
    disabled_border = "rgba(255, 255, 255, 0.08)" if dark else "rgba(0, 0, 0, 0.08)"
    disabled_fg = "rgba(255, 255, 255, 0.35)" if dark else "rgba(0, 0, 0, 0.35)"

    styles["write_map_pair"] = f"""QFrame#SubscribeWriteMapPair {{
    background: {inset};
    border: 1px solid {border};
    border-radius: 8px;
}}"""
    styles["tip_type_unselected"] = f"""QPushButton {{
    background: {inset};
    color: {"rgba(255, 255, 255, 0.82)" if dark else "rgba(26, 26, 26, 0.88)"};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: {hover_inset};
    border-color: {glass_border(strong=True, dark=dark)};
}}"""

    for key in ("write_map_add_btn", "write_map_remove_btn"):
        block = styles.get(key, "")
        block = block.replace("color: #555;", f"color: {disabled_fg};")
        block = block.replace("border-color: #333;", f"border-color: {disabled_border};")
        block = block.replace("background: #252525;", f"background: {disabled_bg};")
        styles[key] = block


def _patch_gateway_form_glass(styles: dict, *, dark: bool) -> None:
    arrow = _down_arrow_from_styles(styles, "form_combo")
    styles["form_input"] = glass_input_stylesheet(radius=10, dark=dark).replace(
        "font-size: 14px", "font-size: 13px"
    )
    if arrow:
        styles["form_combo"] = glass_combo_stylesheet(
            down_arrow_path=arrow,
            radius=10,
            dark=dark,
            font_size=13,
            min_height=20,
            padding="8px 32px 8px 10px",
        )
    if dark:
        shell = (
            "background-color: rgba(0, 0, 0, 0.28);"
            " border: 1px solid rgba(255, 255, 255, 0.14);"
            " border-top: 1px solid rgba(255, 255, 255, 0.18);"
            " border-radius: 10px;"
        )
        hover_border = "rgba(255, 255, 255, 0.22)"
    else:
        shell = (
            "background-color: #ffffff;"
            " border: 1px solid rgba(0, 0, 0, 0.14);"
            " border-radius: 10px;"
        )
        hover_border = "rgba(0, 0, 0, 0.22)"
    hover_rule = (
        f"border-color: {hover_border};"
        if dark
        else f"border: 1px solid {hover_border};"
    )
    styles["form_copyable"] = f"""#CopyableLineEdit {{
    {shell}
    min-height: 36px;
}}
#CopyableLineEdit:hover {{
    {hover_rule}
}}"""
    _patch_gateway_tabs_glass(styles, dark=dark)


def _patch_gateway_tabs_glass(styles: dict, *, dark: bool) -> None:
    """网关注册对话框内页签：玻璃底 + 主色底边，增强活动态对比。"""
    accent = "#0D9488"
    radius = "border-radius: 8px;"
    if dark:
        active_bg = glass_fill(strong=True, dark=True)
        hover_bg = glass_fill(strong=False, dark=True)
        styles["tab_active"] = f"""QPushButton {{
    background: {active_bg};
    color: rgba(255, 255, 255, 0.98);
    border: 1px solid rgba(13, 148, 136, 0.42);
    border-bottom: 2px solid {accent};
    {radius}
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: {active_bg};
    border-color: rgba(13, 148, 136, 0.58);
}}"""
        styles["tab_inactive"] = f"""QPushButton {{
    background: transparent;
    color: rgba(255, 255, 255, 0.48);
    border: 1px solid rgba(255, 255, 255, 0.08);
    {radius}
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: {hover_bg};
    color: rgba(255, 255, 255, 0.82);
    border-color: rgba(255, 255, 255, 0.14);
}}"""
    else:
        styles["tab_active"] = f"""QPushButton {{
    background: rgba(255, 255, 255, 0.96);
    color: #0a0a0a;
    border: 1px solid rgba(255, 255, 255, 0.98);
    border-bottom: 2px solid {accent};
    {radius}
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: rgba(255, 255, 255, 1.0);
    border-color: rgba(13, 148, 136, 0.45);
}}"""
        styles["tab_inactive"] = f"""QPushButton {{
    background: rgba(255, 255, 255, 0.40);
    color: #757575;
    border: 1px solid rgba(255, 255, 255, 0.38);
    {radius}
    padding: 7px 20px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: rgba(255, 255, 255, 0.62);
    color: #434343;
    border-color: rgba(0, 0, 0, 0.12);
}}"""


def _patch_dropdown_glass(styles: dict, *, dark: bool) -> None:
    if dark:
        styles["menu"] = f"""QWidget {{
    background: {glass_fill(strong=True, dark=True)};
    border: 1px solid {glass_border(strong=True, dark=True)};
    border-top: 1px solid {glass_highlight_border(dark=True)};
    border-radius: 10px;
    padding: 4px;
}}"""
        hover = "rgba(255, 255, 255, 0.08)"
        pressed = "rgba(255, 255, 255, 0.12)"
        text = "rgba(255, 255, 255, 0.92)"
    else:
        styles["menu"] = f"""QWidget {{
    background: {glass_fill(strong=True, dark=False)};
    border: 1px solid {glass_border(strong=False, dark=False)};
    border-top: 1px solid {glass_highlight_border(dark=False)};
    border-radius: 10px;
    padding: 4px;
}}"""
        hover = "rgba(0, 0, 0, 0.06)"
        pressed = "rgba(0, 0, 0, 0.10)"
        text = "#262626"
    styles["button"] = f"""QPushButton {{
    background: transparent;
    color: {text};
    border: none;
    text-align: left;
    padding: 6px 12px;
    font-size: 14px;
    border-radius: 6px;
    margin: 0 2px;
    min-height: 28px;
}}
QPushButton:pressed {{
    background: {pressed};
}}
QPushButton:hover {{
    background: {hover};
}}"""


def _patch_button_glass(styles: dict, *, dark: bool) -> None:
    fill = glass_fill(strong=False, dark=dark)
    border = glass_border(strong=False, dark=dark)
    hover_bg = "rgba(255, 255, 255, 0.08)" if dark else "rgba(0, 0, 0, 0.06)"
    pressed_bg = "rgba(255, 255, 255, 0.14)" if dark else "rgba(0, 0, 0, 0.10)"
    text = "rgba(255, 255, 255, 0.92)" if dark else "#262626"
    styles["http_dropdown"] = f"""QPushButton {{
    background: {fill};
    color: {text};
    border: 1px solid {border};
    border-left: none;
    border-top: 1px solid {glass_highlight_border(dark=dark)};
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
    font-size: 16px;
    text-align: center;
}}
QPushButton:hover {{
    background: {glass_fill(strong=True, dark=dark)};
}}
QPushButton:pressed {{
    background: {pressed_bg};
}}
QPushButton:focus, QPushButton:focus-visible {{
    outline: none;
    border-color: rgba(13, 148, 136, 0.45);
}}"""
    if not dark:
        return
    hover = "rgba(255, 255, 255, 0.08)"
    pressed = "rgba(255, 255, 255, 0.14)"
    checked_bg = glass_fill(strong=True, dark=True)
    icon_base = f"""QPushButton {{
    border: none;
    background: transparent;
    color: rgba(255, 255, 255, 0.72);
    border-radius: 8px;
}}
QPushButton:hover {{
    background: {hover};
    color: rgba(255, 255, 255, 0.92);
}}
QPushButton:pressed {{
    background: {pressed};
}}
QPushButton:focus, QPushButton:focus-visible {{
    outline: none;
    background: {hover};
}}
QPushButton:checked {{
    background: {checked_bg};
    border: 1px solid rgba(13, 148, 136, 0.45);
    color: #0D9488;
}}"""
    styles["sidebar_icon"] = icon_base
    styles["sidebar_icon_active"] = f"""QPushButton {{
    border: 1px solid rgba(13, 148, 136, 0.45);
    background: {checked_bg};
    color: #0D9488;
    border-radius: 8px;
}}
QPushButton:hover {{
    background: {glass_fill(strong=True, dark=True)};
    border-color: rgba(13, 148, 136, 0.65);
}}
QPushButton:pressed {{
    background: {pressed};
}}
QPushButton:focus, QPushButton:focus-visible {{
    outline: none;
}}"""


def _patch_file_dialog_form_glass(styles: dict, *, dark: bool) -> None:
    if "input" in styles:
        styles["input"] = glass_form_fields_stylesheet(radius=8, dark=dark)
    styles["cancel_button"] = _glass_dialog_cancel_button(dark=dark)
    styles["confirm_button"] = _glass_dialog_primary_button(dark=dark)


def _glass_dialog_cancel_button(*, dark: bool) -> str:
    if dark:
        return """QPushButton {
    background-color: rgba(0, 0, 0, 0.28);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-top: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 14px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: rgba(0, 0, 0, 0.34);
    border-color: rgba(255, 255, 255, 0.22);
}
QPushButton:pressed {
    background-color: rgba(0, 0, 0, 0.40);
}"""
    return f"""QPushButton {{
    background: {glass_fill(strong=True, dark=False)};
    color: #434343;
    border: 1px solid {glass_border(dark=False)};
    border-top: 1px solid {glass_highlight_border(dark=False)};
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 14px;
}}
QPushButton:hover {{
    background: rgba(255, 255, 255, 0.82);
    color: #262626;
}}"""


def _glass_dialog_primary_button(*, dark: bool) -> str:
    if dark:
        return """QPushButton {
    background: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background: #14B8A6;
}
QPushButton:pressed {
    background: #0F766E;
}"""
    return """QPushButton {
    background: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background: #14B8A6;
}
QPushButton:pressed {
    background: #0F766E;
}"""


def _patch_point_detail_glass(styles: dict, *, dark: bool) -> None:
    styles["content_panel"] = glass_frame_stylesheet(
        object_name="content_widget", radius=12, strong=False, dark=dark
    )


def _patch_scrollbar_glass(styles: dict, *, dark: bool) -> None:
    if dark:
        track = "transparent"
        handle = "rgba(255, 255, 255, 0.22)"
        handle_hover = "rgba(255, 255, 255, 0.38)"
        handle_pressed = "rgba(13, 148, 136, 0.55)"
    else:
        track = "transparent"
        handle = "rgba(0, 0, 0, 0.18)"
        handle_hover = "rgba(0, 0, 0, 0.28)"
        handle_pressed = "rgba(13, 148, 136, 0.45)"
    styles["custom_scrollbar"] = f"""QScrollBar:vertical {{
    background: {track};
    width: 6px;
    margin: 2px 0;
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
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {{
    height: 0;
    background: transparent;
}}
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: {track};
    height: 6px;
    margin: 0 2px;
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
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {{
    width: 0;
    background: transparent;
}}
QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {{
    background: transparent;
}}"""


def _patch_confirm_dialog_buttons(styles: dict, *, dark: bool) -> None:
    styles["cancel_button"] = _glass_dialog_cancel_button(dark=dark)
    if dark:
        styles["confirm_button"] = """QPushButton {
    background: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background: #14B8A6;
}
QPushButton:pressed {
    background: #0F766E;
}"""
    else:
        styles["confirm_button"] = """QPushButton {
    background: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background: #14B8A6;
}"""


def _patch_form_glass(styles: dict, *, dark: bool) -> None:
    arrow = _down_arrow_from_styles(styles, "combo_box")
    styles["input"] = glass_line_edit_stylesheet(radius=8, dark=dark)
    if arrow:
        combo = glass_combo_stylesheet(
            down_arrow_path=arrow, radius=8, dark=dark, font_size=14, padding="6px 28px 6px 10px"
        )
        styles["combo_box"] = combo
        http = combo.replace(
            "border-radius: 8px;",
            (
                "border-top-left-radius: 8px;\n"
                "    border-bottom-left-radius: 8px;\n"
                "    border-top-right-radius: 0px;\n"
                "    border-bottom-right-radius: 0px;"
            ),
            1,
        )
        styles["http"] = http
    if dark:
        neutral = """QPushButton {
    background-color: rgba(0, 0, 0, 0.28);
    color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: rgba(0, 0, 0, 0.34);
    border-color: rgba(255, 255, 255, 0.22);
}
QPushButton:pressed {
    background-color: rgba(0, 0, 0, 0.40);
}"""
        primary = """QPushButton {
    background-color: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #14B8A6;
}
QPushButton:pressed {
    background-color: #0F766E;
}"""
        edit_primary = """QPushButton {
    background-color: rgba(0, 122, 204, 0.85);
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: rgba(0, 122, 204, 1);
}
QPushButton:pressed {
    background-color: rgba(0, 98, 170, 1);
}"""
    else:
        neutral = f"""QPushButton {{
    background: {glass_fill(strong=True, dark=False)};
    color: #434343;
    border: 1px solid {glass_border(dark=False)};
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: rgba(255, 255, 255, 0.82);
}}"""
        primary = """QPushButton {
    background-color: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #14B8A6;
}
QPushButton:pressed {
    background-color: #0F766E;
}"""
        edit_primary = """QPushButton {
    background-color: #0D9488;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #14B8A6;
}"""
    styles["button"] = primary
    styles["detail_edit_primary"] = edit_primary
    styles["detail_edit_secondary"] = neutral
    styles["detail_close"] = neutral
