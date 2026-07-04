import importlib

from PyQt6.QtCore import Qt


class UiCoreAbstract:
    """UI核心抽象基类，封装UI的核心逻辑"""

    def __init__(self, parent=None):
        self.parent = parent

    def apply_style(self, widget, style_category, style_name):
        """应用样式到组件"""
        if widget:
            global_style_manager = importlib.import_module("utils.style_manager").global_style_manager
            widget.setStyleSheet(global_style_manager.get_style(style_category, style_name))
            from utils.qt_font_utils import fix_widget_font_if_needed

            fix_widget_font_if_needed(widget)

    def set_cursor(self, widget, cursor_type=Qt.CursorShape.PointingHandCursor):
        """设置组件的鼠标指针"""
        if widget:
            widget.setCursor(cursor_type)

    def set_focus_policy(self, widget, focus_policy=Qt.FocusPolicy.StrongFocus):
        """设置组件的焦点策略"""
        if widget:
            widget.setFocusPolicy(focus_policy)
