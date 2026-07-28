"""浅色主题下各样式分类的手动补丁（自动变换无法覆盖的场景）。

Theme Parity（与深色 mqtt_page 同结构，仅换 token）：
- 日志区：log_container / log_toolbar / log_plain_edit → transparent + 顶部分割线
- 分割线：section_divider / action_separator / log_toolbar_* → 1px border-subtle
- 工具栏控件：inset 胶囊壳（surface-inset + 1px border），见 surface_styles.mqtt_log_*
- 设备列表底：surface-inset（theme_palette.surface_device_list）
"""

from __future__ import annotations

from utils.design_tokens import color, primary_rgba, radius, state_layer_hover, state_layer_pressed
from utils.surface_styles import (
    flat_combo_stylesheet,
    flat_input_stylesheet,
    mqtt_log_clear_chip_stylesheet,
    mqtt_log_count_badge_stylesheet,
    mqtt_log_icon_btn_stylesheet,
    mqtt_log_search_line_stylesheet,
    mqtt_log_toolbar_combo_stylesheet,
)


def _lt(name: str) -> str:
    return color(name, dark=False)


def apply_light_patches(light_palettes: dict, down_arrow_path: str) -> None:
    from utils.styles.palette_pipeline import finalize_light_palettes

    finalize_light_palettes(light_palettes, down_arrow_path)


def _patch_light_dialog_styles(light_palettes: dict, down_arrow_path: str) -> None:
    from utils.dialog_light_styles import apply_light_dialog_patches

    apply_light_dialog_patches(light_palettes, down_arrow_path)


def _patch_light_mqtt_message_popup(light_palettes: dict) -> None:
    """MQTT 消息弹层：浅色用 foreground/muted，避免白字留在浅底上。"""
    from utils.styles.mqtt_message_popup import build_styles

    light_palettes["mqtt_message_popup"] = build_styles(
        down_arrow_path="",
        calendar_path="",
        dark=False,
    )


def _patch_light_toolbar_buttons(light_palettes: dict) -> None:
    """浅色模式顶栏/侧栏工具按钮：面色状态层，无边框。"""
    button = light_palettes.get("button")
    if button is None:
        return

    fg = _lt("foreground")
    muted = _lt("muted")
    hover = state_layer_hover(dark=False)
    pressed = state_layer_pressed(dark=False)
    focus_bg = primary_rgba(0.12)
    active_bg = primary_rgba(0.12)
    active_hover = primary_rgba(0.16)
    active_fg = _lt("primary-hover")

    button["settings"] = f"""QPushButton {{
    background: transparent;
    border: none;
    font-size: 12px;
    color: {muted};
    text-align: center;
}}
QPushButton:pressed {{
    background: {pressed};
    color: {fg};
}}
QPushButton:focus {{
    outline: none;
    background: transparent;
    color: {muted};
}}
QPushButton:focus-visible {{
    outline: none;
    background: {focus_bg};
    color: {fg};
    border-radius: 4px;
}}
QPushButton:hover {{
    background: {hover};
    color: {fg};
}}"""
    button["sidebar_menu"] = f"""QPushButton {{
    background: transparent;
    border: none;
    font-size: 14px;
    color: {muted};
    text-align: center;
    padding: 0px;
    border-radius: 4px;
}}
QPushButton:pressed {{
    background: {pressed};
    color: {fg};
    border-radius: 4px;
}}
QPushButton:focus {{
    outline: none;
    background: transparent;
    color: {muted};
}}
QPushButton:focus-visible {{
    outline: none;
    background: {focus_bg};
    color: {fg};
    border-radius: 4px;
}}
QPushButton:hover {{
    background: {hover};
    color: {fg};
    border-radius: 4px;
}}"""
    button["settings_active"] = f"""QPushButton {{
    background: {active_bg};
    border: none;
    font-size: 12px;
    color: {active_fg};
    text-align: center;
    border-radius: 15px;
}}
QPushButton:pressed {{
    background: {primary_rgba(0.18)};
    color: {active_fg};
    border-radius: 15px;
}}
QPushButton:focus {{
    outline: none;
    background: {active_bg};
    color: {active_fg};
    border-radius: 15px;
}}
QPushButton:focus-visible {{
    outline: none;
    background: {active_hover};
    color: {active_fg};
    border-radius: 15px;
}}
QPushButton:hover {{
    background: {active_hover};
    color: {active_fg};
    border-radius: 15px;
}}"""
    chip_bg = _lt("surface-inset")
    chip_hover = _lt("input-inset-hover")
    chip_border = _lt("border")
    button["settings_text_button"] = f"""QPushButton {{
    background: {chip_bg};
    border: 1px solid {chip_border};
    font-size: 11px;
    font-weight: 600;
    color: {fg};
    text-align: center;
    border-radius: 6px;
    padding: 0px 6px;
    margin: 0px;
    min-height: 26px;
    max-height: 26px;
    height: 26px;
}}
QPushButton:pressed {{
    background: {pressed};
    border: 1px solid {chip_border};
    color: {fg};
    border-radius: 6px;
}}
QPushButton:focus {{
    outline: none;
    background: {chip_bg};
    border: 1px solid {chip_border};
    color: {fg};
    border-radius: 6px;
}}
QPushButton:focus-visible {{
    outline: none;
    background: {focus_bg};
    border: 1px solid {chip_border};
    color: {active_fg};
    border-radius: 6px;
}}
QPushButton:hover {{
    background: {chip_hover};
    border: 1px solid {chip_border};
    color: {fg};
    border-radius: 6px;
}}"""
    active_solid = _lt("primary")
    active_solid_hover = _lt("primary-hover")
    on_primary = _lt("on-primary")
    button["settings_text_button_active"] = f"""QPushButton {{
    background: {active_solid};
    border: 1px solid {active_solid};
    font-size: 11px;
    font-weight: 600;
    color: {on_primary};
    text-align: center;
    border-radius: 6px;
    padding: 0px 6px;
    margin: 0px;
    min-height: 26px;
    max-height: 26px;
    height: 26px;
}}
QPushButton:pressed {{
    background: {active_solid_hover};
    border: 1px solid {active_solid_hover};
    color: {on_primary};
    border-radius: 6px;
}}
QPushButton:focus {{
    outline: none;
    background: {active_solid};
    border: 1px solid {active_solid};
    color: {on_primary};
    border-radius: 6px;
}}
QPushButton:focus-visible {{
    outline: none;
    background: {active_solid_hover};
    border: 1px solid {active_solid_hover};
    color: {on_primary};
    border-radius: 6px;
}}
QPushButton:hover {{
    background: {active_solid_hover};
    border: 1px solid {active_solid_hover};
    color: {on_primary};
    border-radius: 6px;
}}"""
    button["sidebar_icon"] = f"""QPushButton {{
    border: none;
    background: transparent;
    color: {muted};
    border-radius: 8px;
}}
QPushButton:pressed {{
    background: {pressed};
}}
QPushButton:focus {{
    outline: none;
}}
QPushButton:focus-visible {{
    outline: none;
    background: {hover};
    border-radius: 8px;
}}
QPushButton:hover {{
    background: {hover};
}}
QPushButton:checked {{
    background: {chip_bg};
    border: none;
}}"""
    button["sidebar_icon_active"] = f"""QPushButton {{
    border: none;
    background: {chip_bg};
    color: {fg};
    border-radius: 8px;
}}
QPushButton:pressed {{
    background: {chip_hover};
}}
QPushButton:focus {{
    outline: none;
}}
QPushButton:focus-visible {{
    outline: none;
    background: {chip_hover};
    border-radius: 8px;
}}
QPushButton:hover {{
    background: {chip_hover};
}}"""
    button["publish"] = f"""QPushButton {{
    border: none;
    background: transparent;
    color: {muted};
}}
QPushButton:pressed {{
    background: {pressed};
}}
QPushButton:focus {{
    outline: none;
}}
QPushButton:focus-visible {{
    outline: none;
    background: {focus_bg};
    border-radius: 4px;
}}
QPushButton:hover {{
    background: {hover};
}}"""
    button["window_control"] = f"""QPushButton {{
    background: transparent;
    border: none;
    border-radius: 3px;
    padding: 0px;
    font-size: 16px;
    color: {muted};
    text-align: center;
}}
QPushButton:pressed {{
    background: {pressed};
    color: {fg};
}}
QPushButton:focus {{
    outline: none;
    background: transparent;
    color: {muted};
}}
QPushButton:focus-visible {{
    outline: none;
    background: transparent;
    color: {muted};
}}
QPushButton:hover {{
    background: {hover};
    color: {fg};
}}"""
    button["window_control_close"] = f"""QPushButton {{
    background: transparent;
    border: none;
    border-radius: 3px;
    padding: 0;
    margin: 0;
    font-size: 16px;
    color: {muted};
    text-align: center;
}}
QPushButton:pressed {{
    background: {pressed};
    color: {fg};
}}
QPushButton:focus {{
    outline: none;
    background: #E81123;
    color: #ffffff;
}}
QPushButton:focus-visible {{
    outline: none;
    background: #E81123;
    color: #ffffff;
}}
QPushButton:hover {{
    background: #E81123;
    color: #ffffff;
}}"""

def _patch_light_tab_bar_styles(light_palettes: dict) -> None:
    """浅色模式页签栏：面色 + 字重区分 active/inactive。"""
    tab = light_palettes.get("tab")
    if tab is not None:
        canvas = _lt("surface")
        _lt("surface-elevated")
        _lt("foreground")
        tab_inactive = "#4A5654"
        primary = _lt("primary")
        tab["top_container"] = "background: transparent; border: none;"
        tab["bar_container"] = f"background: {canvas}; border: none;"
        tab["normal"] = f"""background: transparent;
border: none;
border-radius: 6px;"""
        # active 底透明，选中面由滑动胶囊指示器承担
        tab["active"] = f"""background: transparent;
border: none;
border-radius: 6px;"""
        tab["label_active"] = f"""background: transparent;
border: none;
color: {primary};
font-size: 14px;
font-weight: 600;"""
        tab["label_inactive"] = f"""background: transparent;
border: none;
color: {tab_inactive};
font-size: 14px;
font-weight: 500;"""


def _patch_light_window_surfaces(light_palettes: dict) -> None:
    """浅色主窗口与滚动条：统一白/浅灰底，避免半透明深色残留。"""
    window_styles = light_palettes.get("window")
    if window_styles is not None:
            window_styles["right_container"] = f"background: {_lt('surface')}; border: none;"
            window_styles["left_container"] = "background: transparent; border: none;"
            window_styles["main_window"] = (
                f"background: {_lt('background')}; "
                f"border-radius: {radius('window')}px; border: none;"
            )
            window_styles["sidebar"] = f"background: {_lt('surface-elevated')}; border: none;"
    scrollbar_styles = light_palettes.get("scrollbar")
    if scrollbar_styles is not None:
            scrollbar_styles["custom_scrollbar"] = """QScrollBar:vertical {
                background: transparent;
                width: 8px;
                margin: 3px 2px 3px 0;
                border: none;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical {
                background: rgba(0, 0, 0, 0.28);
                border: none;
                border-radius: 4px;
                min-height: 32px;
                margin: 2px 1px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(13, 148, 136, 0.55);
            }
            QScrollBar::handle:vertical:pressed {
                background: rgba(13, 148, 136, 0.75);
            }
            QScrollBar::handle:vertical:disabled {
                background: rgba(0, 0, 0, 0.12);
            }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0px;
                width: 0px;
                border: none;
                background: transparent;
            }
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {
                background: transparent;
            }
            QScrollBar:horizontal {
                background: transparent;
                height: 8px;
                margin: 0 3px 2px 3px;
                border: none;
                border-radius: 4px;
            }
            QScrollBar::handle:horizontal {
                background: rgba(0, 0, 0, 0.28);
                border: none;
                border-radius: 4px;
                min-width: 32px;
                margin: 1px 2px;
            }
            QScrollBar::handle:horizontal:hover {
                background: rgba(13, 148, 136, 0.55);
            }
            QScrollBar::handle:horizontal:pressed {
                background: rgba(13, 148, 136, 0.75);
            }
            QScrollBar::handle:horizontal:disabled {
                background: rgba(0, 0, 0, 0.12);
            }
            QScrollBar::add-line:horizontal,
            QScrollBar::sub-line:horizontal {
                height: 0px;
                width: 0px;
                border: none;
                background: transparent;
            }
            QScrollBar::add-page:horizontal,
            QScrollBar::sub-page:horizontal {
                background: transparent;
            }"""


def _patch_light_publish_panel(light_palettes: dict) -> None:
    """浅色发布面板：仅标签文字，表面/控件由 glass 层负责。"""
    publish_styles = light_palettes.get("publish_control")
    if publish_styles is None:
            return

    fg = _lt("foreground")
    muted = _lt("muted")
    publish_bg = _lt("surface-inset")
    publish_styles["container"] = (
        f"background: {publish_bg}; "
        "border-radius: 12px; "
        "margin: 0 8px 8px 8px; "
        "border: none;"
    )
    publish_styles["divider"] = "background: transparent; max-height: 0px; margin: 8px 15px; border: none;"
    publish_styles["mode_label"] = f"color: {fg}; font-size: 18px; margin-left: 12px;"
    publish_styles["field_label"] = (
        f"color: {fg}; font-size: 12px; margin: 0 10px; background: transparent;"
    )
    publish_styles["field_label_dimmed"] = (
        f"color: {muted}; font-size: 12px; margin: 0 10px; background: transparent;"
    )
    publish_styles["edit_field_label"] = (
        f"color: {fg}; font-size: 12px; margin: 0; padding: 0; background: transparent;"
    )

def _patch_light_mode_toggle_buttons(light_palettes: dict) -> None:
    """浅色模式发布模式切换：segment 容器面色，无描边。"""
    button_styles = light_palettes.get("button")
    if not button_styles:
            return

    fg = _lt("foreground")
    _lt("surface-elevated")
    surface = _lt("surface")
    inset = _lt("surface-inset")
    primary = _lt("primary")
    primary_hover = _lt("primary-hover")
    on_primary = _lt("on-primary")
    hover = state_layer_hover(dark=False)

    def _light_toggle(radius_css: str, margin_css: str = "margin: 4px 0 0 0;") -> str:
            return f"""QPushButton {{
    background-color: {surface};
    color: {fg};
    border: none;
    {radius_css}
    font-size: 20px;
    {margin_css}
    padding: 0 15px;
}}
QPushButton:!checked:hover {{
    background-color: {inset};
    color: {fg};
}}
QPushButton:pressed {{
    background-color: {hover};
    color: {fg};
}}
QPushButton:checked {{
    background-color: {primary};
    color: {on_primary};
    border: none;
}}
QPushButton:checked:hover {{
    background-color: {primary_hover};
    color: {on_primary};
}}
QPushButton:focus {{
    outline: none;
}}
QPushButton:focus-visible {{
    outline: none;
    background-color: {hover};
}}"""
    button_styles["loop_interval"] = _light_toggle(
            "border-radius: 4px;",
            "margin-top: 4px; margin-right: 10px;",
    )
    button_styles["loop_interval_left"] = _light_toggle(
            "border-top-left-radius: 18px; border-bottom-left-radius: 18px;"
            " border-top-right-radius: 0px; border-bottom-right-radius: 0px;",
    )
    button_styles["loop_interval_right"] = _light_toggle(
            "border-top-left-radius: 0px; border-bottom-left-radius: 0px;"
            " border-top-right-radius: 18px; border-bottom-right-radius: 18px;",
    )

def _patch_light_mqtt_page_styles(light_palettes: dict, down_arrow_path: str) -> None:
    """浅色模式 MQTT 配置页：与深色同结构（surface 画布 + 可见分割线）。"""
    mqtt = light_palettes.get("mqtt_page")
    if mqtt is None:
            return

    canvas = _lt("surface")
    _lt("surface")
    fg = _lt("foreground")
    _lt("muted")
    primary = _lt("primary")
    primary_hover = _lt("primary-hover")
    on_primary = _lt("on-primary")
    elevated = _lt("surface-elevated")
    inset = _lt("surface-inset")

    mqtt["page"] = f"""background: {canvas};
border-top-left-radius: 4px;
border-top-right-radius: 4px;
border-bottom-left-radius: 0px;
border-bottom-right-radius: 0px;
border: none;"""
    mqtt["right_content_container"] = f"""background: {canvas};
border-top-right-radius: 4px;
border-bottom-right-radius: 0px;
border: none;"""
    mqtt["left_title_container"] = f"""background: {canvas};
border-top-left-radius: 4px;
border-bottom-left-radius: 0px;
border: none;"""
    mqtt["config_label"] = f"""color: {fg};
font-size: 24px;
font-weight: bold;
text-align: center;
letter-spacing: 1px;
margin-top: 0px;
margin-bottom: 12px;"""
    mqtt["service_config_label"] = f"""color: {fg};
font-size: 18px;
font-weight: bold;"""
    mqtt["service_config_label_highlight"] = f"""color: {primary_hover};
font-size: 18px;
font-weight: bold;"""
    mqtt["section_accent"] = f"""QFrame#MqttSectionAccent {{
    background-color: {primary};
    border: none;
    border-radius: 2px;
    min-width: 3px;
    max-width: 3px;
}}"""
    mqtt["section_card"] = f"""QFrame#MqttConfigSection {{
    background-color: {elevated};
    border: 1px solid {_lt("border-subtle")};
    border-radius: {radius("xl")}px;
}}"""
    mqtt["section_header"] = f"""QLabel#MqttSectionHeader {{
    color: {fg};
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 0.35px;
    background: transparent;
    padding: 0;
    margin: 0;
}}"""
    border_subtle = _lt("border-subtle")
    mqtt["section_divider"] = f"""QFrame#MqttSectionDivider {{
    background: {border_subtle};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}"""
    mqtt["mqtt_form_label"] = f"""QLabel#MqttFormLabel {{
    color: {fg};
    font-size: 14px;
    font-weight: 500;
    background: transparent;
    min-width: 96px;
}}"""
    mqtt["mqtt_form_input"] = flat_input_stylesheet(dark=False, inset=True)
    mqtt["mqtt_form_combo"] = flat_combo_stylesheet(down_arrow_path=down_arrow_path, dark=False, inset=True)
    mqtt["action_separator"] = f"""QFrame#MqttActionSeparator {{
    background: {border_subtle};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}"""
    mqtt["action_btn_neutral"] = f"""QPushButton#MqttActionButton {{
    background-color: {elevated};
    color: {fg};
    border: none;
    border-radius: 8px;
    padding: 10px 22px 10px 18px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton#MqttActionButton:hover {{
    background-color: {inset};
}}
QPushButton#MqttActionButton:pressed {{
    background-color: {state_layer_pressed(dark=False)};
}}
QPushButton#MqttActionButton:disabled {{
    color: {primary_rgba(0.35)};
}}"""
    mqtt["action_btn_primary"] = f"""QPushButton#MqttActionButton {{
    background-color: {primary};
    color: {on_primary};
    border: none;
    border-radius: 8px;
    padding: 10px 22px 10px 18px;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.3px;
}}
QPushButton#MqttActionButton:hover {{
    background-color: {primary_hover};
}}
QPushButton#MqttActionButton:pressed {{
    background-color: #0B6B62;
}}
QPushButton#MqttActionButton:disabled {{
    background-color: {primary_rgba(0.35)};
    color: rgba(255, 255, 255, 0.72);
}}"""
    mqtt["action_btn_primary_busy"] = f"""QPushButton#MqttActionButton {{
    background-color: {primary};
    color: {on_primary};
    border: none;
    border-radius: 8px;
    padding: 10px 22px 10px 34px;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.3px;
}}
QPushButton#MqttActionButton:disabled {{
    background-color: {primary};
    color: {on_primary};
}}"""
    mqtt["action_btn_danger"] = """QPushButton#MqttActionButton {
    background-color: #dc2626;
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 10px 22px 10px 18px;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.3px;
}
QPushButton#MqttActionButton:hover {
    background-color: #ef4444;
}
QPushButton#MqttActionButton:pressed {
    background-color: #b91c1c;
}
QPushButton#MqttActionButton:disabled {
    background-color: rgba(220, 38, 38, 0.35);
    color: rgba(255, 255, 255, 0.72);
}"""
    mqtt["action_btn_loading"] = f"""QPushButton#MqttActionButton {{
    background-color: {primary_rgba(0.18)};
    color: {primary_hover};
    border: none;
    border-radius: 8px;
    padding: 10px 22px 10px 18px;
    font-size: 14px;
    font-weight: 600;
}}
QPushButton#MqttActionButton:disabled {{
    background-color: {primary_rgba(0.18)};
    color: {primary_hover};
    border: none;
}}"""
    mqtt["log_status_toggle"] = f"""QPushButton#MqttLogToggle {{
    background-color: transparent;
    color: {primary};
    border: none;
    outline: none;
    font-size: 12px;
    font-weight: 500;
    font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
    padding: 2px 8px;
    border-radius: 0px;
}}
QPushButton#MqttLogToggle:hover {{
    background-color: {inset};
    color: {primary_hover};
}}
QPushButton#MqttLogToggle[logVisible="true"] {{
    color: #0D9488;
}}
QPushButton#MqttLogToggle[logVisible="true"]:hover {{
    color: #0F766E;
    background-color: {inset};
}}
QPushButton#MqttLogToggle:disabled {{
    color: {primary};
    background-color: transparent;
}}
QPushButton#MqttLogToggle:focus {{
    outline: none;
    border: none;
}}"""
    _patch_light_log_container_styles(light_palettes, down_arrow_path)
def _patch_light_log_container_styles(light_palettes: dict, down_arrow_path: str) -> None:
    """浅色模式日志容器：与深色同结构（透明底 + 分割线 + inset 控件壳）。"""
    mqtt = light_palettes.get("mqtt_page")
    if mqtt is None:
            return

    canvas = _lt("surface")
    fg = _lt("foreground")
    border_subtle = _lt("border-subtle")
    sel_bg = "rgba(255, 213, 79, 0.30)"
    sel_fg = "#000000"

    mqtt["log_container"] = f"""QWidget#MqttLogContainer {{
    background: {canvas};
    border-top: 1px solid {border_subtle};
    border-radius: 0px;
}}"""
    mqtt["log_toolbar"] = """QWidget#MqttLogToolbar {
    background: transparent;
}"""
    mqtt["log_toolbar_hdivider"] = f"""QFrame#MqttLogToolbarDivider {{
    background: {border_subtle};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}"""
    mqtt["log_toolbar_vdivider"] = f"""background: {border_subtle};
border: none;
max-width: 1px;
min-width: 1px;"""
    mqtt["log_clear_chip"] = mqtt_log_clear_chip_stylesheet(dark=False)
    mqtt["log_toolbar_combo"] = mqtt_log_toolbar_combo_stylesheet(
        down_arrow_path=down_arrow_path, dark=False
    )
    mqtt["log_count_badge"] = mqtt_log_count_badge_stylesheet(dark=False)
    mqtt["log_search_line"] = mqtt_log_search_line_stylesheet(dark=False)
    mqtt["log_icon_btn"] = mqtt_log_icon_btn_stylesheet(dark=False)
    mqtt["log_text_edit"] = f"""QTextEdit#MqttLogTextEdit {{
    background: transparent;
    color: {fg};
    font-family: 'Consolas', 'Cascadia Mono', 'Microsoft YaHei UI', monospace;
    font-size: 12px;
    border: none;
    padding: 12px 14px;
    selection-background-color: {sel_bg};
    selection-color: {sel_fg};
}}
QTextEdit#MqttLogTextEdit:focus {{
    outline: none;
}}"""
    mqtt["log_plain_edit"] = f"""QPlainTextEdit#MqttLogPlainEdit {{
    background: transparent;
    color: {fg};
    font-family: 'Consolas', 'Cascadia Mono', 'Microsoft YaHei UI', monospace;
    font-size: 12px;
    border: none;
    padding: 12px 14px;
    selection-background-color: {sel_bg};
    selection-color: {sel_fg};
}}
QPlainTextEdit#MqttLogPlainEdit:focus {{
    outline: none;
}}"""

    mqtt["scroll_area"] = """QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: rgba(0, 0, 0, 0.28);
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(13, 148, 136, 0.55);
}
QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical {
    background: none;
}"""