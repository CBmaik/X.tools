from PyQt6.QtWidgets import QMenu, QWidget, QStyleFactory
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtCore import Qt, pyqtSignal

from utils.qt_font_utils import ensure_positive_point_size

_COMMON_MENU_STYLE = """
    QMenu {
        background-color: #2a2c2f;
        border: 1px solid #404346;
        border-radius: 6px;
        padding: 6px 0;
    }
    QMenu::item {
        background-color: transparent;
        color: white;
        padding: 8px 20px 8px 16px;
        font-size: 14px;
        min-width: 0px;
        border: none;
    }
    QMenu::item:hover {
        background-color: #3a3d40;
        border-radius: 4px;
    }
    QMenu::item:selected {
        background-color: rgba(255, 255, 255, 0.2);
        color: white;
        border-radius: 4px;
    }
    QMenu::icon {
        width: 0px;
        height: 0px;
        max-width: 0px;
        margin: 0px;
        padding: 0px;
    }
    QMenu::indicator {
        width: 0px;
        height: 0px;
        max-width: 0px;
        margin: 0px;
        padding: 0px;
    }
    QMenu::separator {
        height: 0px;
        margin: 0px;
        padding: 0px;
        background: transparent;
    }
"""

class CommonMenu(QMenu):
    """公共QMenu组件
    
    提供统一的菜单样式和功能
    """
    
    # 信号：菜单选项被点击
    option_clicked = pyqtSignal(str)
    
    def __init__(self, parent=None):
        """初始化公共菜单
        
        Args:
            parent: 父组件
        """
        super().__init__(parent)

        self.menu_items = []

        # Fusion 下样式表可折叠图标列，避免 Windows 原生样式将 emoji 绘成左侧彩色竖条
        fusion = QStyleFactory.create("Fusion")
        if fusion is not None:
            self.setStyle(fusion)
        self.setStyleSheet(_COMMON_MENU_STYLE)
        self.setTearOffEnabled(False)

        self.installEventFilter(self)
    
    def eventFilter(self, source, event):
        """事件过滤器，用于处理鼠标悬停事件"""
        from PyQt6.QtCore import QEvent
        from PyQt6.QtGui import QCursor
        
        if event.type() == QEvent.Type.MouseMove:
            # 为菜单项设置小手光标
            action = self.actionAt(event.pos())
            if action:
                self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            else:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        elif event.type() == QEvent.Type.Enter:
            # 鼠标进入菜单时设置小手光标
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        elif event.type() == QEvent.Type.Leave:
            # 鼠标离开菜单时恢复箭头光标
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        
        return super().eventFilter(source, event)
    
    def add_option(self, text, callback=None, icon=None):
        """添加菜单项
        
        Args:
            text: 菜单项文本
            callback: 点击回调函数
            icon: 菜单项图标（emoji或图标路径）
        
        Returns:
            QAction: 创建的菜单项
        """
        # 如果提供了图标，将图标添加到文本前面
        display_text = text
        if icon:
            display_text = f"{icon} {text}"
        
        # 存储菜单项文本
        self.menu_items.append(display_text)
        
        action = self.addAction(display_text)
        action.setIconVisibleInMenu(False)

        def on_action_triggered():
            # 发射选项点击信号
            self.option_clicked.emit(text)
            # 调用回调函数
            if callback:
                callback()
        
        action.triggered.connect(on_action_triggered)
        return action
    
    def add_separator(self):
        """添加分隔线"""
        super().addSeparator()
    
    def _calculate_menu_width(self):
        """计算菜单的宽度
        
        Returns:
            int: 菜单的宽度
        """
        if not self.menu_items:
            return 140  # 默认宽度

        # 勿在 QMenu 下挂 QWidget：exec 弹出时会在首项上方多出一行空白条
        font = ensure_positive_point_size(self.font(), default_pt=14)
        font.setPointSize(14)
        metrics = QFontMetrics(font)
        
        # 计算最长文本的宽度
        max_width = 0
        for item_text in self.menu_items:
            text_width = metrics.horizontalAdvance(item_text)
            if text_width > max_width:
                max_width = text_width
        
        # 添加内边距
        menu_width = max_width + 56  # 28px * 2 (左右内边距)
        
        # 设置最小宽度
        if menu_width < 120:
            menu_width = 120
        
        return menu_width
    
    def show_at(self, pos):
        """在指定位置显示菜单
        
        Args:
            pos: 显示位置
        """
        menu_width = self._calculate_menu_width()
        self.setMinimumWidth(menu_width)
        self.setMaximumWidth(menu_width)
        
        self.exec(pos)
