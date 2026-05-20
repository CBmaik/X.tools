from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QHBoxLayout, QPushButton
from PyQt6.QtCore import Qt
from components.dialogs.base_dialog import EnhancedDialogBase
from utils.logger import global_logger

class EnvManagementDialog(EnhancedDialogBase):
    """环境管理弹窗"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_widget = parent
        self.init_ui()
    
    def init_ui(self):
        """初始化UI"""
        # 计算弹窗大小（为主窗口的95%）
        if self.parent_widget:
            parent_width = self.parent_widget.window().width()
            parent_height = self.parent_widget.window().height()
            dialog_width = int(parent_width * 0.95)
            dialog_height = int(parent_height * 0.95)
            # 确保弹窗尺寸合理
            dialog_width = max(dialog_width, 600)  # 最小宽度600
            dialog_height = max(dialog_height, 600)  # 最小高度600
        else:
            # 如果没有父窗口，使用默认尺寸
            dialog_width = 800
            dialog_height = 600
        
        # 设置弹窗大小
        if self.parent_widget:
            host_widget = self.parent_widget.window()
            host_width = host_widget.width()
            host_height = host_widget.height()
            dialog_width = min(dialog_width, max(host_width - 40, 600))
            dialog_height = min(dialog_height, max(host_height - 40, 500))
        self.setFixedSize(dialog_width, dialog_height)
        
        # 创建内容部件
        content_widget = QWidget(self)
        content_widget.setStyleSheet("background: rgba(34, 36, 39, 0.95); border-radius: 4px;")
        
        # 创建主布局
        main_layout = QVBoxLayout(content_widget)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建顶部容器，包含环境管理文本和关闭按钮
        top_container = QWidget(content_widget)
        top_container.setStyleSheet("background: transparent;")
        top_layout = QHBoxLayout(top_container)
        top_layout.setSpacing(0)
        top_layout.setContentsMargins(15, 15, 15, 15)
        
        # 添加环境管理文本
        env_label = QLabel("环境管理")
        env_label.setStyleSheet("color: #ffffff; font-size: 14px; font-weight: 500;")
        top_layout.addWidget(env_label)
        
        # 添加伸缩项，使关闭按钮靠右
        top_layout.addStretch(1)
        
        # 添加关闭按钮
        close_button = QPushButton("×")
        close_button.setFixedSize(24, 24)
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: white;
                border: none;
                font-size: 18px;
                font-weight: bold;
            }
            QPushButton:hover {
                color: #cccccc;
            }
        """)
        
        # 关闭按钮点击事件
        def on_close_clicked():
            global_logger.debug("关闭按钮点击")
            self.close_dialog()
        
        close_button.clicked.connect(on_close_clicked)
        top_layout.addWidget(close_button)
        
        # 创建水平布局，分为左侧和右侧
        middle_layout = QHBoxLayout()
        middle_layout.setSpacing(0)
        middle_layout.setContentsMargins(0, 0, 0, 0)
        
        # 左侧区域（四分之一宽度）
        left_container = QWidget(content_widget)
        left_container.setStyleSheet("background: transparent;")
        left_container.setFixedWidth(int(dialog_width * 0.25))
        left_layout = QVBoxLayout(left_container)
        left_layout.setSpacing(15)
        left_layout.setContentsMargins(0, 15, 0, 15)  # 左右间距为0px
        
        # 添加"全局"文本
        global_label = QLabel("全局")
        global_label.setStyleSheet("color: rgba(255, 255, 255, 0.5); font-size: 14px; font-weight: 500;")
        left_layout.addWidget(global_label)
        
        # 添加"全局变量"按钮
        global_vars_button = QPushButton("全局变量")
        global_vars_button.setCursor(Qt.CursorShape.PointingHandCursor)
        global_vars_button.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #ffffff;
                border: none;
                padding: 8px 12px;
                font-size: 18px;
                text-align: left;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.1);
            }
        """)
        left_layout.addWidget(global_vars_button)
        
        # 添加"全局参数"按钮
        global_params_button = QPushButton("全局参数")
        global_params_button.setCursor(Qt.CursorShape.PointingHandCursor)
        global_params_button.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #ffffff;
                border: none;
                padding: 8px 12px;
                font-size: 18px;
                text-align: left;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.1);
            }
        """)
        left_layout.addWidget(global_params_button)
        
        # 添加"环境"文本
        env_label = QLabel("环境")
        env_label.setStyleSheet("color: rgba(255, 255, 255, 0.5); font-size: 14px; font-weight: 500;")
        left_layout.addWidget(env_label)
        
        # 按钮点击事件
        def on_global_vars_clicked():
            global_logger.debug("全局变量按钮点击")
            # 这里可以添加全局变量相关的逻辑
            # 隐藏tab页
            if hasattr(self, 'tab_widget'):
                self.tab_widget.hide()
            # 更新按钮样式
            global_vars_button.setStyleSheet("""
                QPushButton {
                    background: rgba(255, 255, 255, 0.2);
                    color: #ffffff;
                    border: none;
                    padding: 8px 12px;
                    font-size: 18px;
                    text-align: left;
                }
                QPushButton:hover {
                    background: rgba(255, 255, 255, 0.3);
                }
            """)
            global_params_button.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    color: #ffffff;
                    border: none;
                    padding: 8px 12px;
                    font-size: 18px;
                    text-align: left;
                }
                QPushButton:hover {
                    background: rgba(255, 255, 255, 0.1);
                }
            """)
        
        def on_global_params_clicked():
            global_logger.debug("全局参数按钮点击")
            # 这里可以添加全局参数相关的逻辑
            # 显示tab页
            if hasattr(self, 'tab_widget'):
                self.tab_widget.show()
            # 更新按钮样式
            global_params_button.setStyleSheet("""
                QPushButton {
                    background: rgba(255, 255, 255, 0.2);
                    color: #ffffff;
                    border: none;
                    padding: 8px 12px;
                    font-size: 18px;
                    text-align: left;
                }
                QPushButton:hover {
                    background: rgba(255, 255, 255, 0.3);
                }
            """)
            global_vars_button.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    color: #ffffff;
                    border: none;
                    padding: 8px 12px;
                    font-size: 18px;
                    text-align: left;
                }
                QPushButton:hover {
                    background: rgba(255, 255, 255, 0.1);
                }
            """)
        
        global_vars_button.clicked.connect(on_global_vars_clicked)
        global_params_button.clicked.connect(on_global_params_clicked)
        
        left_layout.addStretch(1)
        
        # 横向分割线（与右侧容器分割线样式一致）
        from PyQt6.QtWidgets import QFrame
        horizontal_divider = QFrame(content_widget)
        horizontal_divider.setFrameShape(QFrame.Shape.HLine)
        horizontal_divider.setFrameShadow(QFrame.Shadow.Sunken)
        horizontal_divider.setStyleSheet("background-color: rgba(255, 255, 255, 0.1); height: 0.5px;")
        
        # 竖向分割线
        divider = QFrame(content_widget)
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setFrameShadow(QFrame.Shadow.Sunken)
        divider.setStyleSheet("background-color: rgba(255, 255, 255, 0.1); width: 1px;")
        
        # 右侧区域（四分之三宽度）
        right_container = QWidget(content_widget)
        right_container.setStyleSheet("background: transparent;")
        right_layout = QVBoxLayout(right_container)
        right_layout.setSpacing(0)
        right_layout.setContentsMargins(0, 0, 0, 0)  # 左右间距为0px
        
        # 添加tab页组件
        from PyQt6.QtWidgets import QTabWidget
        tab_widget = QTabWidget(right_container)
        # 设置选项卡光标为小手
        tab_bar = tab_widget.tabBar()
        tab_bar.setCursor(Qt.CursorShape.PointingHandCursor)
        tab_widget.setStyleSheet("""
            QTabWidget {
                background: transparent;
                border: none;
            }
            QTabBar {
                background: transparent;
                color: rgba(255, 255, 255, 0.5);
                font-size: 14px;
            }
            QTabBar::tab {
                padding: 8px 16px;
                margin-right: 2px;
                background: transparent;
                border: none;
                border-bottom: 2px solid transparent;
                color: rgba(255, 255, 255, 0.5);
            }
            QTabBar::tab:selected {
                color: #ffffff;
                border-bottom-color: #0078d7;
            }
            QTabBar::tab:hover {
                color: rgba(255, 255, 255, 0.8);
            }
            QTabWidget::pane {
                background: transparent;
                border: none;
            }
        """)
        
        # 创建Params tab
        from components.http.http_params_widget import HttpParamsWidget
        params_tab = QWidget()
        params_tab.setStyleSheet("background: transparent;")
        params_layout = QVBoxLayout(params_tab)
        params_layout.setContentsMargins(0, 0, 0, 0)
        
        # 添加Params组件
        self.params_widget = HttpParamsWidget(params_tab)
        params_layout.addWidget(self.params_widget)
        
        # 创建Headers tab
        headers_tab = QWidget()
        headers_tab.setStyleSheet("background: transparent;")
        headers_layout = QVBoxLayout(headers_tab)
        headers_layout.setContentsMargins(0, 0, 0, 0)
        
        # 添加Headers组件（禁用key=value格式解析）
        self.headers_widget = HttpParamsWidget(headers_tab, show_buttons=True, parse_key_value_format=False)
        headers_layout.addWidget(self.headers_widget)
        
        # 添加tab页
        tab_widget.addTab(headers_tab, "Headers")
        tab_widget.addTab(params_tab, "Params")
        
        # 初始隐藏tab页
        tab_widget.hide()
        
        # 添加tab页到右侧布局
        right_layout.addWidget(tab_widget, 1)  # 设置stretch factor为1，使tab页扩展
        
        # 添加伸缩项，将按钮推到底部
        right_layout.addStretch(0)
        
        # 创建按钮容器，固定在底部
        button_container = QWidget(right_container)
        button_container.setStyleSheet("background: transparent;")
        button_layout = QHBoxLayout(button_container)
        button_layout.setSpacing(10)
        button_layout.setContentsMargins(15, 15, 15, 15)
        
        # 添加伸缩项，使按钮靠右
        button_layout.addStretch(1)
        
        # 添加保存并关闭按钮
        save_close_button = QPushButton("保存并关闭")
        save_close_button.setFixedWidth(100)
        save_close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        save_close_button.setStyleSheet("""
            QPushButton {
                background-color: #57b98f;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #4aa87f;
            }
            QPushButton:pressed {
                background-color: #3d876a;
            }
        """)
        
        # 添加保存按钮
        save_button = QPushButton("保存")
        save_button.setFixedWidth(60)
        save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        save_button.setStyleSheet("""
            QPushButton {
                background-color: #0078d7;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #106ebe;
            }
            QPushButton:pressed {
                background-color: #005a9e;
            }
        """)
        
        # 添加按钮到布局
        button_layout.addWidget(save_close_button)
        button_layout.addWidget(save_button)
        
        # 将按钮容器添加到右侧布局
        right_layout.addWidget(button_container, 0)  # 设置stretch factor为0，保持固定高度
        
        # 存储tab页引用
        self.tab_widget = tab_widget
        
        # 创建垂直布局来包含横向分割线和内容
        middle_content_layout = QVBoxLayout()
        middle_content_layout.setSpacing(0)
        middle_content_layout.setContentsMargins(0, 0, 0, 0)
        
        # 添加横向分割线
        middle_content_layout.addWidget(horizontal_divider)
        
        # 创建水平布局，包含左侧、分割线和右侧
        content_layout = QHBoxLayout()
        content_layout.setSpacing(0)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.addWidget(left_container)
        content_layout.addWidget(divider)
        content_layout.addWidget(right_container)
        
        # 将内容布局添加到中间内容布局
        middle_content_layout.addLayout(content_layout)
        
        # 将中间内容布局添加到中间布局
        middle_layout.addLayout(middle_content_layout)
        
        # 将顶部容器和中间布局添加到主布局
        main_layout.addWidget(top_container)
        main_layout.addLayout(middle_layout)
        
        # 保存并关闭按钮点击事件
        def on_save_close_config():
            global_logger.debug("保存并关闭按钮点击")
            # 保存参数配置
            if hasattr(self, 'params_widget'):
                params = self.params_widget.get_params()
                global_logger.debug(f"保存参数配置: {params}")
                # 这里可以添加保存到文件或其他存储的逻辑
            # 保存Headers配置
            if hasattr(self, 'headers_widget'):
                headers = self.headers_widget.get_params()
                global_logger.debug(f"保存Headers配置: {headers}")
                # 这里可以添加保存到文件或其他存储的逻辑
            self.close_dialog()
        
        # 保存按钮点击事件
        def on_save_config():
            global_logger.debug("保存配置按钮点击")
            # 保存参数配置
            if hasattr(self, 'params_widget'):
                params = self.params_widget.get_params()
                global_logger.debug(f"保存参数配置: {params}")
                # 这里可以添加保存到文件或其他存储的逻辑
            # 保存Headers配置
            if hasattr(self, 'headers_widget'):
                headers = self.headers_widget.get_params()
                global_logger.debug(f"保存Headers配置: {headers}")
                # 这里可以添加保存到文件或其他存储的逻辑
            # 保存后不关闭弹窗
        
        save_close_button.clicked.connect(on_save_close_config)
        save_button.clicked.connect(on_save_config)
        
        # 设置内容部件
        self.set_content_widget(content_widget)
    
    def show_dialog(self):
        """显示弹窗"""
        self.show()
