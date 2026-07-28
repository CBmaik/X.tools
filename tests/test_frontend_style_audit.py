"""前端样式审查修复：P0/P1 语义与 token 回归。"""

from __future__ import annotations


def test_confirm_button_uses_destructive_both_themes():
    from utils.styles.confirm_dialog import build_styles
    from utils.design_tokens import color

    dark = build_styles(down_arrow_path="x", calendar_path="y")
    assert color("destructive", dark=True).lower() in dark["confirm_button"].lower()
    assert "0d9488" not in dark["confirm_button"].lower()

    from utils.style_manager import global_style_manager

    global_style_manager.set_dark_mode(False)
    light_btn = global_style_manager.get_style("confirm_dialog", "confirm_button") or ""
    assert color("destructive", dark=False).lower() in light_btn.lower()
    assert "252, 92, 101" not in light_btn
    global_style_manager.set_dark_mode(True)


def test_detail_dialog_foreground_is_dark_theme_fg():
    from utils.styles.window import build_styles
    from utils.design_tokens import color

    w = build_styles(down_arrow_path="x", calendar_path="y")
    fg = color("foreground", dark=True)
    assert fg.lower() in w["detail_dialog"].lower()
    light_fg = color("foreground", dark=False)
    assert light_fg.lower() not in w["detail_dialog"].lower()


def test_mqtt_status_colors_tokenized():
    from utils.mqtt import MqttConnectionStatus
    from utils.mqtt_status_colors import mqtt_status_color, mqtt_status_indicator_stylesheet
    from utils.design_tokens import color

    assert mqtt_status_color(MqttConnectionStatus.CONNECTED) == color(
        "primary", dark=True
    )
    assert mqtt_status_color(MqttConnectionStatus.FAILED) == color(
        "destructive", dark=True
    )
    css = mqtt_status_indicator_stylesheet(MqttConnectionStatus.CONNECTED)
    assert "#00ff00" not in css.lower()
    assert "00ff00" not in css.lower()


def test_brand_html_not_black():
    from utils.theme_styles import xtools_workspace_brand_html
    from utils.style_manager import global_style_manager

    global_style_manager.set_dark_mode(True)
    html = xtools_workspace_brand_html("mqtt")
    assert "color: black" not in html.lower()
    assert "color:#000" not in html.replace(" ", "").lower()


def test_radius_tokens_extended():
    from utils.design_tokens import radius

    assert radius("xs") == 4
    assert radius("xl") == 16
    assert radius("pill") == 15
    assert radius("window") == 10


def test_light_border_token_not_transparent():
    from utils.design_tokens import color

    assert color("border", dark=False) != "transparent"
    assert color("border", dark=False).startswith("#")
