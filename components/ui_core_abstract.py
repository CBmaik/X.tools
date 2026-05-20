import importlib
from PyQt6.QtWidgets import QPushButton, QHBoxLayout
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon
from PyQt6.QtSvgWidgets import QSvgWidget

class UiCoreAbstract:
    """UI核心抽象基类，封装UI的核心逻辑"""
    
    def __init__(self, parent=None):
        self.parent = parent
    
    def apply_style(self, widget, style_category, style_name):
        """应用样式到组件"""
        if widget:
            global_style_manager = importlib.import_module('utils.style_manager').global_style_manager
            widget.setStyleSheet(global_style_manager.get_style(style_category, style_name))
    
    def set_cursor(self, widget, cursor_type=Qt.CursorShape.PointingHandCursor):
        """设置组件的鼠标指针"""
        if widget:
            widget.setCursor(cursor_type)
    
    def set_focus_policy(self, widget, focus_policy=Qt.FocusPolicy.StrongFocus):
        """设置组件的焦点策略"""
        if widget:
            widget.setFocusPolicy(focus_policy)

class ButtonCoreAbstract(UiCoreAbstract):
    """按钮核心抽象基类，封装按钮的核心逻辑"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
    
    def create_button(self, text="", style_category="button", style_name="default"):
        """创建按钮"""
        button = QPushButton(text, self.parent)
        self.set_cursor(button)
        self.set_focus_policy(button)
        self.apply_style(button, style_category, style_name)
        return button
    
    def set_button_size(self, button, width, height):
        """设置按钮大小"""
        if button:
            button.setMinimumSize(width, height)

class IconCoreAbstract(UiCoreAbstract):
    """图标核心抽象基类，封装图标的核心逻辑"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
    
    def get_icon_path(self, icon_path):
        """获取图标路径"""
        global_path_manager = importlib.import_module('utils.path_manager').global_path_manager
        return global_path_manager.get_icon_path(icon_path)
    
    def create_svg_icon(self, icon_path, size=QSize(16, 16)):
        """创建SVG图标"""
        try:
            # 创建一个新的布局来放置SVG图标
            icon_layout = QHBoxLayout()
            icon_layout.setSpacing(0)
            icon_layout.setContentsMargins(0, 0, 0, 0)
            
            # 创建SVG组件
            svg_widget = QSvgWidget(icon_path)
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