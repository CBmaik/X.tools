"""主题管理模块（空实现，保持API兼容）"""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal, QObject


class GlobalThemeManager(QObject):
    theme_changed = pyqtSignal(str)
    
    def __init__(self) -> None:
        super().__init__()


global_theme_manager = GlobalThemeManager()
