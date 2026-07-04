"""小泰AI模块初始化"""
from __future__ import annotations

import logging

from PyQt6.QtWidgets import QWidget

from utils.xiaotai.components.floating_icon import XiaotaiFloatingIcon
from utils.xiaotai.controller.chat_controller import XiaotaiUiController

_logger = logging.getLogger(__name__)


def install_xiaotai_floating_icon(parent: QWidget, show_default: bool = False) -> XiaotaiFloatingIcon:
    """在指定父组件上安装小泰AI悬浮图标
    
    Args:
        parent: 父组件，通常为主窗口或主容器
        show_default: 是否默认显示，默认False（不显示）
        
    Returns:
        XiaotaiFloatingIcon: 创建的悬浮图标组件
    """
    floating_icon = XiaotaiFloatingIcon(parent, host=parent)
    floating_icon.place_default()
    
    if show_default:
        floating_icon.show()
        floating_icon.raise_()
    
    _logger.info("[XiaotaiAI] 悬浮图标已挂载")
    return floating_icon


def install_xiaotai_ui_controller(host: QWidget, anchor: QWidget) -> XiaotaiUiController:
    """安装小泰AI聊天控制器
    
    Args:
        host: 主窗口对象
        anchor: 锚点组件，用于定位弹窗
        
    Returns:
        XiaotaiUiController: 创建的聊天控制器
    """
    controller = XiaotaiUiController(host, anchor)
    _logger.info("[XiaotaiAI] UI控制器已初始化")
    return controller


def install_app_hooks() -> None:
    """安装小泰AI应用级钩子"""
    _logger.info("[XiaotaiAI] 应用钩子已安装")
