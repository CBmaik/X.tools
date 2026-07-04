from PyQt6.QtWidgets import QScrollBar
from PyQt6.QtCore import Qt, QTimer
from utils.style_manager import global_style_manager

class CustomScrollBar(QScrollBar):
    """自定义滚动条组件，支持4px宽度和光标检测的隐藏显示逻辑"""
    
    def __init__(self, orientation=Qt.Orientation.Vertical, parent=None):
        super().__init__(orientation, parent)
        self.parent = parent
        
        # 初始化状态
        self.is_hovered = False
        self.is_scrolling = False
        self.container_has_cursor = False
        self.auto_hide_timer = None
        
        # 设置样式
        scrollbar_style = global_style_manager.get_style('scrollbar', 'custom_scrollbar')
        self.setStyleSheet(scrollbar_style)
        self.init_auto_hide_timer()
        
        # 连接信号
        self.valueChanged.connect(self._on_scroll)
        
        # 初始隐藏滚动条
        self.hide()
    
    def init_auto_hide_timer(self):
        """初始化自动隐藏定时器"""
        hide_ms = 1000
        try:
            from utils.log.config import config as log_config

            hide_ms = int(getattr(log_config, "SCROLLBAR_HIDE_DELAY", hide_ms) or hide_ms)
        except Exception:
            pass
        self.auto_hide_timer = QTimer(self)
        self.auto_hide_timer.setSingleShot(True)
        self.auto_hide_timer.setInterval(max(200, hide_ms))
        self.auto_hide_timer.timeout.connect(self._auto_hide)
    
    def apply_theme(self) -> None:
        """主题切换后刷新滚动条样式。"""
        self.setStyleSheet(global_style_manager.get_style("scrollbar", "custom_scrollbar"))
    
    def enterEvent(self, event) -> None:
        """鼠标进入事件，显示滚动条"""
        self.is_hovered = True
        self._show_scrollbar()
        super().enterEvent(event)
    
    def leaveEvent(self, event) -> None:
        """鼠标离开事件，延迟隐藏滚动条（避免 viewport→轨道 移动时闪烁消失）"""
        self.is_hovered = False
        if self.auto_hide_timer and not self.container_has_cursor:
            self.auto_hide_timer.start()
        else:
            self._hide_scrollbar()
        super().leaveEvent(event)
    
    def _on_scroll(self):
        """滚动事件处理"""
        self.is_scrolling = True
        self._show_scrollbar()
        # 光标在内容区内时由容器保持常显，无需自动隐藏定时器
        if self.auto_hide_timer and not self.container_has_cursor:
            self.auto_hide_timer.start()
    
    def _show_scrollbar(self):
        """显示滚动条"""
        self.show()
        
    def _hide_scrollbar(self):
        """隐藏滚动条"""
        # 只有在没有悬停、没有滚动且容器没有光标时才隐藏
        if not self.is_hovered and not self.is_scrolling and not self.container_has_cursor:
            self.hide()
    
    def _auto_hide(self):
        """自动隐藏滚动条"""
        self.is_scrolling = False
        self._hide_scrollbar()
    
    def wheelEvent(self, event):
        """鼠标滚轮事件，显示滚动条"""
        self._show_scrollbar()
        if self.auto_hide_timer and not self.container_has_cursor:
            self.auto_hide_timer.start()
        super().wheelEvent(event)
    
    def set_container_has_cursor(self, has_cursor):
        """设置容器是否有光标"""
        self.container_has_cursor = has_cursor
        if has_cursor:
            if self.auto_hide_timer:
                self.auto_hide_timer.stop()
            self._show_scrollbar()
        elif not self.is_hovered:
            if self.auto_hide_timer:
                self.auto_hide_timer.start()
            else:
                self._hide_scrollbar()
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            # 停止自动隐藏定时器
            if hasattr(self, 'auto_hide_timer') and self.auto_hide_timer:
                self.auto_hide_timer.stop()
                # 断开信号连接
                try:
                    self.auto_hide_timer.timeout.disconnect()
                except TypeError:
                    pass
            
            # 断开valueChanged信号连接
            try:
                self.valueChanged.disconnect(self._on_scroll)
            except TypeError:
                pass
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"清理自定义滚动条资源失败: {e}")
