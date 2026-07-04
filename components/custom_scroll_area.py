from PyQt6.QtWidgets import QScrollArea, QWidget
from PyQt6.QtCore import QEvent, Qt
from components.custom_scrollbar import CustomScrollBar
from utils.style_manager import global_style_manager

class CustomScrollArea(QScrollArea):
    """自定义滚动区域组件，使用自定义滚动条"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        
        # 设置滚动区域属性
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        
        # 创建自定义滚动条
        self.vertical_scrollbar = CustomScrollBar(Qt.Orientation.Vertical, self)
        self.horizontal_scrollbar = CustomScrollBar(Qt.Orientation.Horizontal, self)
        
        # 设置自定义滚动条
        self.setVerticalScrollBar(self.vertical_scrollbar)
        self.setHorizontalScrollBar(self.horizontal_scrollbar)
        
        # 设置样式
        scroll_area_style = global_style_manager.get_style('scrollbar', 'custom_scroll_area')
        self.setStyleSheet(scroll_area_style)

        self.viewport().installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.viewport():
            et = event.type()
            if et == QEvent.Type.Enter:
                self.vertical_scrollbar.set_container_has_cursor(True)
                self.horizontal_scrollbar.set_container_has_cursor(True)
            elif et == QEvent.Type.Leave:
                self.vertical_scrollbar.set_container_has_cursor(False)
                self.horizontal_scrollbar.set_container_has_cursor(False)
        return False

    def setWidget(self, widget: QWidget) -> None:
        """设置滚动区域的widget"""
        super().setWidget(widget)

    def wheelEvent(self, event):
        """鼠标滚轮事件，传递给滚动条处理"""
        self.vertical_scrollbar.wheelEvent(event)
        super().wheelEvent(event)
