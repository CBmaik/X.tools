from PyQt6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QMenu, QLabel, QWidgetAction, QSizePolicy
from PyQt6.QtCore import Qt, pyqtSignal
from utils.logger import global_logger
from utils.components.http.http_styles import METHOD_COLORS, http_menu_stylesheet, RADIUS_MD, BORDER_SUBTLE


class HttpMethodButton(QWidget):
    """HTTP请求方式按钮下拉框组件"""
    
    # 自定义信号
    method_changed = pyqtSignal(str)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        
        # 组件状态
        self.current_method = "GET"
        
        self.method_colors = METHOD_COLORS
        
        # 初始化UI
        self.init_ui()
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建水平布局
        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        
        self._bar_height = 32
        self.setFixedHeight(self._bar_height)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        # 创建按钮
        self.button = QPushButton(self)
        self.button.setFixedHeight(self._bar_height)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 创建菜单
        self.menu = QMenu(self)
        self.menu.setStyleSheet(http_menu_stylesheet())
        
        # 添加HTTP方法选项，每个选项使用对应的颜色
        for method in ["GET", "POST", "PUT", "DELETE", "PATCH"]:
            # 创建自定义widget action
            widget_action = QWidgetAction(self)
            # 创建标签
            label = QLabel(method, self)
            label.setFixedHeight(26)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            # 设置小手光标
            label.setCursor(Qt.CursorShape.PointingHandCursor)
            # 设置标签的样式
            if method in self.method_colors:
                text_color, _ = self.method_colors[method]
                style = f"""
                    QLabel {{
                        color: {text_color};
                        font-size: 14px;
                        font-weight: bold;
                        padding: 6px 20px;
                        background-color: transparent;
                        border-radius: 4px;
                    }}
                    QLabel:hover {{
                        background-color: rgba(255, 255, 255, 0.2);
                    }}
                """
                label.setStyleSheet(style)
            # 连接鼠标点击事件
            label.mousePressEvent = lambda event, m=method: self.on_method_selected(m)
            widget_action.setDefaultWidget(label)
            self.menu.addAction(widget_action)
        
        # 连接按钮点击信号
        self.button.clicked.connect(self.show_menu)
        
        # 将按钮添加到布局
        layout.addWidget(self.button)
        
        # 初始化样式
        self.update_button_style("GET")
    
    def show_menu(self):
        """显示下拉菜单"""
        # 在按钮下方显示菜单
        self.menu.exec(self.button.mapToGlobal(self.button.rect().bottomLeft()))
    
    def on_method_selected(self, method):
        """处理方法选择"""
        self.current_method = method
        self.update_button_style(method)
        global_logger.debug(f"HTTP请求方式选择: {method}")
        # 关闭下拉菜单
        self.menu.close()
        # 发射信号
        self.method_changed.emit(method)
    
    def update_button_style(self, method):
        """更新按钮样式"""
        if method in self.method_colors:
            text_color, bg_color = self.method_colors[method]
            hover_bg = bg_color.replace("0.2", "0.32")
            pressed_bg = bg_color.replace("0.2", "0.42")
            style = f"""
                QPushButton {{
                    background-color: {bg_color};
                    color: {text_color};
                    border: 1px solid {BORDER_SUBTLE};
                    border-right: none;
                    border-top-left-radius: {RADIUS_MD}px;
                    border-bottom-left-radius: {RADIUS_MD}px;
                    padding: 4px;
                    font-size: 13px;
                    font-weight: 600;
                    text-align: center;
                    outline: none;
                }}
                QPushButton:hover {{
                    background-color: {hover_bg};
                    border-color: rgba(255, 255, 255, 0.2);
                }}
                QPushButton:pressed {{
                    background-color: {pressed_bg};
                }}
            """
            self.button.setStyleSheet(style)
            self.button.setText(method)
            self._sync_method_width(method)

    def _method_button_width(self, method: str) -> int:
        widths = {
            "GET": 72,
            "POST": 76,
            "PUT": 64,
            "DELETE": 88,
            "PATCH": 80,
        }
        return widths.get(method, 80)

    def _sync_method_width(self, method: str):
        width = self._method_button_width(method)
        self.button.setFixedWidth(width)
        self.setFixedWidth(width)
    
    def get_current_method(self):
        """获取当前选择的请求方式"""
        return self.current_method
    
    def set_current_method(self, method):
        """设置当前请求方式"""
        if method in self.method_colors:
            self.current_method = method
            self.update_button_style(method)
