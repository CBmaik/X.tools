"""MQTT 连接状态指示色（design_tokens，深浅可读）。"""

from __future__ import annotations

from utils.design_tokens import color, radius
from utils.theme_palette import is_app_dark


def mqtt_status_color(status) -> str:
    """返回状态对应的背景色 hex/token。"""
    from utils.mqtt import MqttConnectionStatus

    dark = is_app_dark()
    mapping = {
        MqttConnectionStatus.DISCONNECTED: color("muted", dark=dark),
        MqttConnectionStatus.CONNECTING: color("accent", dark=dark),
        MqttConnectionStatus.RECONNECTING: color("accent", dark=dark),
        MqttConnectionStatus.CONNECTED: color("primary", dark=dark),
        MqttConnectionStatus.FAILED: color("destructive", dark=dark),
    }
    return mapping.get(status, mapping[MqttConnectionStatus.DISCONNECTED])


def mqtt_status_indicator_stylesheet(status) -> str:
    r = radius("xs")
    bg = mqtt_status_color(status)
    return f"border-radius: {r}px; background-color: {bg};"
