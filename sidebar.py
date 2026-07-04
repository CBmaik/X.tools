from PyQt6.QtWidgets import QWidget, QVBoxLayout, QPushButton, QLabel
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from utils.logger import global_logger

from utils.design_tokens import color as token_color

_TUTORIAL_WIKI_URL = "https://chintsso.feishu.cn/wiki/WBopwwXTLiDKaYk2SHLcEOocnnb"
_PUBLISH_VALUE_LINK_COLOR = token_color("link")


class Sidebar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        
        # 延迟导入需要的模块
        from utils.style_manager import global_style_manager
        from utils.sidebar_event_manager import SidebarEventManager
        from utils.sidebar_animation_manager import SidebarAnimationManager
        
        # 初始宽度设置为70（展开）
        from utils.qt_scale import scaled

        self.setFixedWidth(scaled(70, self))
        self.setStyleSheet(global_style_manager.get_style('window', 'sidebar'))
        
        # 初始化侧边栏布局
        self.init_layout()
        
        # 初始化管理器（先初始化，以便后续组件可以使用）
        self.event_manager = SidebarEventManager(self)
        self.animation_manager = SidebarAnimationManager(self)
        
        # 初始化菜单按钮
        self.init_menu_button()
        # 调整菜单按钮初始位置到侧边栏右上角
        self.menu_btn.move(40, 0)
        
        # 初始化图标
        self.init_icons()
    
    def init_layout(self):
        """初始化侧边栏布局"""
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(0)
        self.layout.setContentsMargins(0, 0, 0, 0)
    
    def init_menu_button(self):
        """初始化菜单按钮"""
        # 延迟导入需要的模块
        from utils.style_manager import global_style_manager
        from utils.qt_scale import scaled

        self.menu_btn = QPushButton("≡", self.parent)
        self.menu_btn.setFixedSize(scaled(30, self), scaled(30, self))
        # 优化按钮样式，去除背景和边框，仅显示文字
        self.menu_btn.setStyleSheet(global_style_manager.get_style('button', 'settings'))
        # 设置小手光标
        self.menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_btn.setToolTip("菜单")
        self.menu_btn.move(0, 0)  # 初始位置：左侧容器左上角
        # 提高按钮的z-order，确保显示在最上层
        self.menu_btn.setParent(self.parent)  # 确保按钮的父组件是主窗口
        self.menu_btn.clicked.connect(self.animation_manager.toggle_sidebar)
        # 强制设置按钮为可见
        self.menu_btn.setVisible(True)
        # 确保按钮可见
        self.menu_btn.show()
        # 确保按钮始终显示在最上层
        self.menu_btn.raise_()
    
    def init_icons(self):
        """初始化侧边栏图标"""
        # 延迟导入需要的模块
        from components.custom_button import IconButton
        
        # 创建统一图标容器
        self.icon_container = QWidget(self)
        self.icon_container.setStyleSheet("background: transparent;")
        self.icon_layout = QVBoxLayout(self.icon_container)
        self.icon_layout.setSpacing(30)  # 设置图标间距为30px
        self.icon_layout.setContentsMargins(0, 0, 0, 0)
        self.icon_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # 创建MQTT图标按钮
        self.mqtt_icon = IconButton(self.icon_container, icon_path="creatives/mqtt.svg", style_category="button", style_name="sidebar_icon")
        self.mqtt_icon.setFixedSize(60, 60)  # 设置按钮大小为60x60像素
        self.mqtt_icon.set_icon_size(60, 60)  # 设置图标大小为60x60像素
        self.mqtt_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mqtt_icon.setToolTip("MQTT")
        self.mqtt_icon.setCheckable(True)  # 设置为可选中状态
        # 连接点击事件
        self.mqtt_icon.clicked.connect(self.event_manager.on_mqtt_icon_clicked)
        
        # 将图标按钮添加到统一图标布局
        self.icon_layout.addWidget(self.mqtt_icon, 0, Qt.AlignmentFlag.AlignCenter)
        
        # 将统一图标容器添加到侧边栏布局，设置为垂直居中
        self.layout.addWidget(self.icon_container, 1, Qt.AlignmentFlag.AlignCenter)

        # AI标签向上移动30px的间距
        ai_top_spacing = QWidget(self)
        ai_top_spacing.setFixedHeight(30)
        ai_top_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(ai_top_spacing)

        # AI字母标签（可点击）
        self.ai_label = QLabel("AI", self)
        self.ai_label.setObjectName("SidebarAiLabel")
        self.ai_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ai_label.setStyleSheet("""
            QLabel#SidebarAiLabel {
                font-size: 18px;
                font-weight: bold;
                color: #0D9488;
                background: transparent;
            }
        """)
        self.ai_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ai_label.mousePressEvent = self.on_ai_label_clicked
        self.layout.addWidget(self.ai_label, 0, Qt.AlignmentFlag.AlignCenter)

        # AI标签与主题切换按钮之间的间距
        ai_theme_spacing = QWidget(self)
        ai_theme_spacing.setFixedHeight(8)
        ai_theme_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(ai_theme_spacing)

        self._init_theme_toggle()
        self.layout.addWidget(self.theme_toggle_btn, 0, Qt.AlignmentFlag.AlignCenter)

        theme_tutorial_spacing = QWidget(self)
        theme_tutorial_spacing.setFixedHeight(8)
        theme_tutorial_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(theme_tutorial_spacing)

        self.tutorial_link = QLabel(self)
        self.tutorial_link.setObjectName("SidebarTutorialLink")
        # RichText 的 <a> 由 QTextDocument 绘制，QSS 的 QLabel a 不生效，须内联 style + 调色板
        self.tutorial_link.setText(
            f'<a href="{_TUTORIAL_WIKI_URL}" '
            f'style="color:{_PUBLISH_VALUE_LINK_COLOR}; text-decoration:underline;">使用教程</a>'
        )
        self.tutorial_link.setTextFormat(Qt.TextFormat.RichText)
        self.tutorial_link.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tutorial_link.setOpenExternalLinks(True)
        self.tutorial_link.setCursor(Qt.CursorShape.PointingHandCursor)
        link_hex = token_color("link")
        link_color = QColor(link_hex)
        pal = self.tutorial_link.palette()
        for group in (
            QPalette.ColorGroup.Active,
            QPalette.ColorGroup.Inactive,
            QPalette.ColorGroup.Disabled,
        ):
            pal.setColor(group, QPalette.ColorRole.Link, link_color)
            pal.setColor(group, QPalette.ColorRole.LinkVisited, link_color)
        self.tutorial_link.setPalette(pal)
        self.tutorial_link.setStyleSheet("""
            QLabel#SidebarTutorialLink {
                font-size: 10px;
                background: transparent;
            }
        """)
        self.layout.addWidget(self.tutorial_link, 0, Qt.AlignmentFlag.AlignCenter)

        tutorial_download_spacing = QWidget(self)
        tutorial_download_spacing.setFixedHeight(30)
        tutorial_download_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(tutorial_download_spacing)
        
        # 创建Download图标按钮
        self.download_icon = IconButton(self, icon_path="creatives/Download.svg", style_category="button", style_name="publish")
        self.download_icon.setFixedSize(35, 35)  # 设置按钮大小为35x35像素
        self.download_icon.set_icon_size(35, 35)  # 设置图标大小为35x35像素
        self.download_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_icon.setToolTip("下载")
        
        # 将Download图标按钮添加到侧边栏布局，居中显示
        self.layout.addWidget(self.download_icon, 0, Qt.AlignmentFlag.AlignCenter)
        
        # 添加4px间距
        version_spacing = QWidget(self)
        version_spacing.setFixedHeight(4)
        version_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(version_spacing)
        
        # 添加版本号显示
        self.version_label = QLabel(self)
        self.version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.version_label.setStyleSheet("""
            color: #c7c7c7;
            font-size: 10px;
            background: transparent;
        """)
        # 读取版本号
        self.load_version()
        self.layout.addWidget(self.version_label, 0, Qt.AlignmentFlag.AlignCenter)
        
        # 添加4px底部间距，使版本号和下载图标向上移动4px
        bottom_spacing = QWidget(self)
        bottom_spacing.setFixedHeight(4)
        bottom_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(bottom_spacing)

    def _init_theme_toggle(self) -> None:
        from components.theme_toggle_button import ThemeToggleButton

        self.theme_toggle_btn = ThemeToggleButton(self)

    def apply_theme(self) -> None:
        from utils.style_manager import global_style_manager
        from utils.theme_palette import text_muted

        self.setStyleSheet(global_style_manager.get_style("window", "sidebar"))
        self.theme_toggle_btn.apply_theme()

        self.version_label.setStyleSheet(f"""
            color: {text_muted()};
            font-size: 10px;
            background: transparent;
        """)

        for icon in (self.mqtt_icon, self.download_icon):
            if icon is not None:
                icon.apply_theme()
    
    def load_version(self):
        """从version.txt文件读取版本号"""
        try:
            # 延迟导入需要的模块
            from utils.path_manager import global_path_manager
            
            version_file_path = global_path_manager.get_resource_path("version.txt")
            with open(version_file_path, 'r', encoding='utf-8') as f:
                version = f.read().strip()
            # 只取第一行作为版本号
            version = version.split('\n')[0]
            self.version_label.setText(f"v{version}")
        except Exception as e:
            print(f"读取版本号失败: {e}")
            self.version_label.setText("v1.0.0")
    
    def set_mqtt_icon_clicked_callback(self, callback):
        """设置MQTT图标点击回调函数"""
        self.event_manager.set_mqtt_icon_clicked_callback(callback)
    
    def set_active_button(self, button_type):
        """设置激活的按钮（仅 MQTT 工作区）。"""
        if button_type == 'mqtt':
            self.mqtt_icon.setChecked(True)
    
    def on_ai_label_clicked(self, event):
        """处理AI标签点击事件"""
        if self.parent is not None:
            floating_icon = getattr(self.parent, 'xiaotai_floating_icon', None)
            if floating_icon is not None:
                floating_icon.show()
                floating_icon.raise_()
                # 触发点击事件打开聊天界面
                from PyQt6.QtCore import pyqtSignal
                try:
                    # 尝试触发clicked信号
                    if hasattr(floating_icon, 'clicked') and isinstance(floating_icon.clicked, pyqtSignal):
                        floating_icon.clicked.emit()
                except Exception as e:
                    pass

    def cleanup(self):
        """
        清理所有资源
        """
        try:
            global_logger.debug("开始清理Sidebar资源")

            for attr in ("menu_btn", "mqtt_icon", "download_icon", "theme_toggle_btn"):
                btn = getattr(self, attr, None)
                if not btn:
                    continue
                try:
                    btn.clicked.disconnect()
                except TypeError:
                    pass
                setattr(self, attr, None)

            self.event_manager = None
            self.animation_manager = None

            # 清理引用
            self.parent = None
            self.icon_container = None
            self.tutorial_link = None
            self.theme_toggle_btn = None
            self.version_label = None
            
            global_logger.debug("Sidebar资源清理完成")
        except Exception as e:
            global_logger.error(f"清理Sidebar资源失败: {e}")