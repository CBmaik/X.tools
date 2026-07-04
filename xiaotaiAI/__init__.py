"""小泰AI模块 - AI形象的前端与后端逻辑"""
from __future__ import annotations

# 导出主要组件
from xiaotaiAI.components.floating_icon import XiaotaiFloatingIcon
from xiaotaiAI.components.mascot_avatar import XiaotaiMascotAvatar, MascotVisualState
from xiaotaiAI.components.speech_bubble import (
    hide_xiaotai_hover_bubble,
    hide_xiaotai_speech,
    show_xiaotai_hover_bubble,
    show_xiaotai_speech,
)
from xiaotaiAI.components.chat_popups import XiaotaiInputPopup, XiaotaiReplyPopup
from xiaotaiAI.controller.chat_controller import XiaotaiUiController
from xiaotaiAI.controller.autonomous_controller import XiaotaiAutonomousController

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
    "XiaotaiAutonomousController",
]
