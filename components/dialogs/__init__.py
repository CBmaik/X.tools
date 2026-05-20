"""
弹窗组件模块

提供标准化的弹窗组件，包含以下特性：
- 全屏黑色蒙版层（50%透明度）
- 蒙版与弹窗同步淡入淡出（300ms OutCubic / InCubic）
- 蒙版点击关闭功能
- 键盘Esc键关闭功能
- 嵌套弹窗蒙版引用计数
"""

from .base_dialog import EnhancedDialogBase, DialogMixin, ModalDialog
from .dialog_overlay import (
    DialogOverlay,
    dialog_overlay_controller,
    parallel_fade_in,
    parallel_fade_out,
)
from .form_dialog import FormDialog

__all__ = [
    'EnhancedDialogBase',
    'DialogMixin',
    'ModalDialog',
    'DialogOverlay',
    'dialog_overlay_controller',
    'parallel_fade_in',
    'parallel_fade_out',
    'FormDialog',
]
