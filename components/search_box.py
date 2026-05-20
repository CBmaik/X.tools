from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLineEdit, QPushButton, QMenu
from PyQt6.QtGui import QAction
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from utils.style_manager import global_style_manager
from utils.path_manager import global_path_manager
from utils.components.http.http_styles import (
    http_menu_stylesheet,
    search_add_button_stylesheet,
    search_input_stylesheet,
)
from components.background_blur_mixin import BackgroundBlurMixin

class SearchBox(QWidget, BackgroundBlurMixin):
    """搜索框组件"""
    
    def __init__(self, parent=None, placeholder="搜索...", on_search=None, on_new_interface=None, on_new_interface_dir=None):
        super().__init__(parent)
        self.on_search = on_search
        self.on_new_interface = on_new_interface
        self.on_new_interface_dir = on_new_interface_dir
        self.placeholder = placeholder
        self.init_ui()
    
    def init_ui(self):
        """初始化搜索框UI"""
        # 创建水平布局
        layout = QHBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 0, 2, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        
        # 设置容器背景色
        self.setStyleSheet(global_style_manager.get_style('file_list', 'container'))
        
        # 初始化背景模糊效果
        background_style = global_style_manager.get_style('file_list', 'background_blur')
        self.init_background_blur(parent=self, background_style=background_style, border_radius=8)
        
        # 创建搜索输入框
        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText(self.placeholder)
        self.search_input.setStyleSheet(search_input_stylesheet())
        
        # 连接搜索信号
        self.search_input.returnPressed.connect(self._on_search)
        
        # 创建新增按钮
        self.add_button = QPushButton(self)
        self.add_button.setFixedSize(32, 32)
        # 设置增加图标
        add_icon_path = global_path_manager.get_icon_path("add.svg")
        self.add_button.setIcon(QIcon(add_icon_path))
        # 设置小手光标
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.setStyleSheet(search_add_button_stylesheet())
        
        # 创建下拉菜单
        self.add_menu = QMenu(self)
        self.add_menu.setStyleSheet(http_menu_stylesheet())
        # 设置下拉菜单的光标
        self.add_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 添加菜单项
        new_interface_action = QAction("📄 新建接口", self)
        new_interface_action.triggered.connect(self._on_new_interface)
        
        new_interface_dir_action = QAction("📁 新建接口目录", self)
        new_interface_dir_action.triggered.connect(self._on_new_interface_dir)
        
        self.add_menu.addAction(new_interface_action)
        self.add_menu.addAction(new_interface_dir_action)
        
        # 连接按钮点击事件，显示下拉菜单
        self.add_button.clicked.connect(self._show_add_menu)
        
        # 连接下拉菜单的鼠标事件
        self.add_menu.enterEvent = self._on_menu_enter
        self.add_menu.leaveEvent = self._on_menu_leave
        
        # 延迟隐藏定时器
        from PyQt6.QtCore import QTimer
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self._hide_add_menu)
        
        # 添加组件到布局
        layout.addWidget(self.search_input, 1)
        layout.addWidget(self.add_button)
        
        # 设置固定高度
        self.setFixedHeight(32)
        
        # 调整背景模糊层的大小，使其只覆盖搜索框部分
        if hasattr(self, 'background_blur'):
            # 计算搜索框的宽度
            search_input_width = self.width() - self.add_button.width() - 8  # 8是间距
            # 设置背景模糊层的大小
            self.background_blur.setGeometry(0, 0, search_input_width, self.height())
    
    def _on_search(self):
        """处理搜索事件"""
        search_text = self.search_input.text().strip()
        if self.on_search:
            self.on_search(search_text)
    
    def get_search_text(self):
        """获取搜索文本"""
        return self.search_input.text().strip()
    
    def set_search_text(self, text):
        """设置搜索文本"""
        self.search_input.setText(text)
    
    def clear(self):
        """清空搜索框"""
        self.search_input.clear()
    
    def _show_add_menu(self):
        """显示下拉菜单"""
        # 停止隐藏定时器
        self.hide_timer.stop()
        # 在按钮下方显示下拉菜单
        pos = self.add_button.mapToGlobal(self.add_button.rect().bottomLeft())
        self.add_menu.exec(pos)
    
    def _hide_add_menu(self):
        """隐藏下拉菜单"""
        if self.add_menu.isVisible():
            self.add_menu.hide()
    

    
    def _on_menu_enter(self, event):
        """鼠标进入下拉菜单时的处理"""
        # 停止隐藏定时器
        self.hide_timer.stop()
    
    def _on_menu_leave(self, event):
        """鼠标离开下拉菜单时的处理"""
        # 启动延迟隐藏定时器
        self.hide_timer.start(300)
    
    def _on_new_interface(self):
        """处理新建接口选项点击事件"""
        if self.on_new_interface:
            self.on_new_interface()
    
    def _on_new_interface_dir(self):
        """处理新建接口目录选项点击事件"""
        if self.on_new_interface_dir:
            self.on_new_interface_dir()
    
    def resizeEvent(self, event):
        """窗口大小变化时调整背景模糊层大小"""
        # 调用父类的resizeEvent方法
        super().resizeEvent(event)
        # 调整背景模糊层的大小，使其只覆盖搜索框部分
        if hasattr(self, 'background_blur'):
            # 计算搜索框的宽度
            search_input_width = self.width() - self.add_button.width() - 8  # 8是间距
            # 设置背景模糊层的大小
            self.background_blur.setGeometry(0, 0, search_input_width, self.height())
