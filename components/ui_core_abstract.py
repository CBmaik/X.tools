from PyQt6.QtWidgets import QHBoxLayout
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon
from PyQt6.QtSvgWidgets import QSvgWidget

from utils.path_manager import global_path_manager
from utils.style_manager import global_style_manager


class UiCoreAbstract:
    """UI核心抽象基类，封装UI的核心逻辑"""
    
    def __init__(self, parent=None):
        self.parent = parent
    
    def apply_style(self, widget, style_category, style_name):
        """应用样式到组件"""
        if widget:
            widget.setStyleSheet(global_style_manager.get_style(style_category, style_name))
    
    def set_cursor(self, widget, cursor_type=Qt.CursorShape.PointingHandCursor):
        """设置组件的鼠标指针"""
        if widget:
            widget.setCursor(cursor_type)
    
    def set_focus_policy(self, widget, focus_policy=Qt.FocusPolicy.StrongFocus):
        """设置组件的焦点策略"""
        if widget:
            widget.setFocusPolicy(focus_policy)

class IconCoreAbstract(UiCoreAbstract):
    """图标核心抽象基类，封装图标的核心逻辑"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
    
    def get_icon_path(self, icon_path):
        """获取图标路径"""
        return global_path_manager.get_icon_path(icon_path)
    
    def create_svg_icon(self, icon_path, size=QSize(16, 16)):
        """创建SVG图标"""
        try:
            # 创建一个新的布局来放置SVG图标
            icon_layout = QHBoxLayout()
            icon_layout.setSpacing(0)
            icon_layout.setContentsMargins(0, 0, 0, 0)
            
            # 创建SVG组件
            from utils.svg_theme import load_themed_svg_widget

            svg_widget = QSvgWidget()
            load_themed_svg_widget(svg_widget, icon_path)
            svg_widget.setFixedSize(size)
            
            # 将SVG组件添加到布局
            icon_layout.addWidget(svg_widget, 0, Qt.AlignmentFlag.AlignCenter)
            
            return svg_widget, icon_layout
        except Exception as e:
            print(f"Failed to load SVG icon: {icon_path}, error: {e}")
            return None, None
    
    def create_png_icon(self, icon_path, size=QSize(16, 16)):
        """创建PNG图标"""
        try:
            icon = QIcon(icon_path)
            return icon
        except Exception as e:
            print(f"Failed to load PNG icon: {icon_path}, error: {e}")
            return None