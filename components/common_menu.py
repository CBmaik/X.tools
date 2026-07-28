"""兼容入口：CommonMenu = 设备卡片抽象出的 FloatingActionMenu。"""

from components.common.floating_action_menu import (
    DEVICE_CARD_MENU_ICONS,
    FloatingActionMenu,
    FloatingMenuRow,
    build_device_card_menu,
)

# 历史名称，全项目统一复用 FloatingActionMenu
CommonMenu = FloatingActionMenu

__all__ = [
    "CommonMenu",
    "FloatingActionMenu",
    "FloatingMenuRow",
    "DEVICE_CARD_MENU_ICONS",
    "build_device_card_menu",
]
