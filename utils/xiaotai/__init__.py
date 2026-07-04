"""小泰AI模块 - AI形象的前端与后端逻辑"""
from __future__ import annotations

from utils.xiaotai.components.floating_icon import XiaotaiFloatingIcon
from utils.xiaotai.components.mascot_avatar import XiaotaiMascotAvatar, MascotVisualState
from utils.xiaotai.components.speech_bubble import (
    hide_xiaotai_hover_bubble,
    hide_xiaotai_speech,
    show_xiaotai_hover_bubble,
    show_xiaotai_speech,
)
from utils.xiaotai.components.chat_popups import XiaotaiInputPopup, XiaotaiReplyPopup
from utils.xiaotai.controller.chat_controller import XiaotaiUiController
from utils.xiaotai.support.theme import global_theme_manager, ThemeTokens
from utils.xiaotai.support.styles import (
    global_style_manager,
    xiaotai_popup_stylesheet,
)
from utils.xiaotai.tools.device_crud_tools import (
    XiaotaiDeviceCrudTools,
    device_crud_tools,
    DeviceCrudError,
    OperationResult,
    DeviceInfo,
    PointInfo,
    EventInfo,
    ServiceInfo,
)


def xiaotai_input_popup_stylesheet() -> str:
    return xiaotai_popup_stylesheet("input")


def xiaotai_reply_popup_stylesheet() -> str:
    return xiaotai_popup_stylesheet("reply")


__all__ = [
    "XiaotaiFloatingIcon",
    "XiaotaiMascotAvatar",
    "MascotVisualState",
    "hide_xiaotai_hover_bubble",
    "hide_xiaotai_speech",
    "show_xiaotai_hover_bubble",
    "show_xiaotai_speech",
    "XiaotaiInputPopup",
    "XiaotaiReplyPopup",
    "XiaotaiUiController",
    "global_theme_manager",
    "ThemeTokens",
    "global_style_manager",
    "xiaotai_input_popup_stylesheet",
    "xiaotai_reply_popup_stylesheet",
    "XiaotaiDeviceCrudTools",
    "device_crud_tools",
    "DeviceCrudError",
    "OperationResult",
    "DeviceInfo",
    "PointInfo",
    "EventInfo",
    "ServiceInfo",
]
