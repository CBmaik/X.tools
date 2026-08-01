from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt
from utils.logger import global_logger

_TUTORIAL_WIKI_URL = "https://chintsso.feishu.cn/wiki/WBopwwXTLiDKaYk2SHLcEOocnnb"
_FEISHU_UPDATE_URL = (
    "https://applink.feishu.cn/client/chat/chatter/add_by_link"
    "?link_token=1e5sb146-278d-48f2-9bcf-17bf793aafdf"
)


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
        
        # 初始化菜单按钮（展开态位置由 animation_manager 统一计算）
        self.init_menu_button()
        # 注意：不在 __init__ 中调用 _position_menu_button()，此时侧栏尚未加入
        # MainWindow 布局，mapTo 坐标不正确。定位延迟到 _step_setup_layout 之后。
        self.animation_manager._update_menu_tooltip()
        self.animation_manager._update_menu_icon()

        # 初始化图标
        self.init_icons()

        # 启动期间隐藏侧栏，避免在 splash 可见时露出按钮和图标
        self.hide()
    
    def init_layout(self):
        """初始化侧边栏布局"""
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(0)
        self.layout.setContentsMargins(0, 0, 0, 0)
    
    def init_menu_button(self):
        """初始化侧栏收起/展开按钮（父级为主窗口，展开时绝对定位在侧栏右上）。"""
        from utils.style_manager import global_style_manager
        from utils.qt_scale import scaled
        from utils.sidebar_animation_manager import SidebarAnimationManager
        from components.common.icon_button import IconButton

        self.menu_btn = IconButton(IconButton.ICON_SIDEBAR, self.parent)
        size = scaled(SidebarAnimationManager.MENU_BTN_SIZE, self)
        self.menu_btn.setFixedSize(size, size)
        self.menu_btn.set_icon_size(max(12, size - 6))
        self.menu_btn.set_line_width(1.25)
        self.menu_btn.setStyleSheet(global_style_manager.get_style("button", "sidebar_menu"))
        self.menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_btn.setParent(self.parent)
        self.menu_btn.clicked.connect(self.animation_manager.toggle_sidebar)
        self.menu_btn.setVisible(False)  # 启动期间不显示，待布局完成后再定位并显示
    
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

        # ALM 工作区入口
        self.alm_icon = IconButton(
            self.icon_container,
            icon_path="creatives/alm.png",
            style_category="button",
            style_name="sidebar_icon",
        )
        self.alm_icon.setFixedSize(60, 60)
        self.alm_icon.set_icon_size(48, 48)
        self.alm_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        self.alm_icon.setToolTip("ALM")
        self.alm_icon.setCheckable(True)
        self.alm_icon.clicked.connect(self.event_manager.on_alm_icon_clicked)

        # 页面性能外挂入口
        self.perf_icon = IconButton(
            self.icon_container,
            icon_path="creatives/perf.png",
            style_category="button",
            style_name="sidebar_icon",
        )
        self.perf_icon.setFixedSize(60, 60)
        self.perf_icon.set_icon_size(48, 48)
        self.perf_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        self.perf_icon.setToolTip("页面性能")
        self.perf_icon.setCheckable(True)
        self.perf_icon.clicked.connect(self.event_manager.on_perf_icon_clicked)

        # BI 看板入口
        self.bi_icon = IconButton(
            self.icon_container,
            icon_path="creatives/bi.png",
            style_category="button",
            style_name="sidebar_icon",
        )
        self.bi_icon.setFixedSize(60, 60)
        self.bi_icon.set_icon_size(48, 48)
        self.bi_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bi_icon.setToolTip("BI")
        self.bi_icon.setCheckable(True)
        self.bi_icon.clicked.connect(self.event_manager.on_bi_icon_clicked)

        # 测试管理入口（打包默认排除；源码运行或 --with-test-mgmt 时启用）
        from components.common.feature_code_store import is_test_mgmt_enabled

        self.test_mgmt_icon = None
        if is_test_mgmt_enabled():
            self.test_mgmt_icon = IconButton(
                self.icon_container,
                icon_path="creatives/test_mgmt.png",
                style_category="button",
                style_name="sidebar_icon",
            )
            self.test_mgmt_icon.setFixedSize(60, 60)
            self.test_mgmt_icon.set_icon_size(48, 48)
            self.test_mgmt_icon.setCursor(Qt.CursorShape.PointingHandCursor)
            self.test_mgmt_icon.setToolTip("测试管理")
            self.test_mgmt_icon.setCheckable(True)
            self.test_mgmt_icon.clicked.connect(
                self.event_manager.on_test_mgmt_icon_clicked
            )

        # 将图标按钮添加到统一图标布局
        self.icon_layout.addWidget(self.mqtt_icon, 0, Qt.AlignmentFlag.AlignCenter)
        self.icon_layout.addWidget(self.alm_icon, 0, Qt.AlignmentFlag.AlignCenter)
        self.icon_layout.addWidget(self.perf_icon, 0, Qt.AlignmentFlag.AlignCenter)
        self.icon_layout.addWidget(self.bi_icon, 0, Qt.AlignmentFlag.AlignCenter)
        if self.test_mgmt_icon is not None:
            self.icon_layout.addWidget(
                self.test_mgmt_icon, 0, Qt.AlignmentFlag.AlignCenter
            )
        
        # 将统一图标容器添加到侧边栏布局，设置为垂直居中
        self.layout.addWidget(self.icon_container, 1, Qt.AlignmentFlag.AlignCenter)
        self.apply_feature_visibility()

        settings_top_spacing = QWidget(self)
        settings_top_spacing.setFixedHeight(12)
        settings_top_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(settings_top_spacing)

        from components.common.sidebar_settings_popup import SettingsGearButton

        self.settings_btn = SettingsGearButton(self)
        self.settings_btn.clicked.connect(self._toggle_settings_popup)
        self.layout.addWidget(self.settings_btn, 0, Qt.AlignmentFlag.AlignCenter)
        self._settings_popup = None

        version_spacing = QWidget(self)
        version_spacing.setFixedHeight(4)
        version_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(version_spacing)

        self.version_label = QLabel(self)
        self.version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from utils.theme_palette import text_muted

        self.version_label.setStyleSheet(f"""
            color: {text_muted()};
            font-size: 10px;
            background: transparent;
        """)
        self.load_version()
        self.layout.addWidget(self.version_label, 0, Qt.AlignmentFlag.AlignCenter)

        bottom_spacing = QWidget(self)
        bottom_spacing.setFixedHeight(4)
        bottom_spacing.setStyleSheet("background: transparent;")
        self.layout.addWidget(bottom_spacing)

    def _toggle_settings_popup(self) -> None:
        popup = self._ensure_settings_popup()
        if popup.isVisible():
            popup.close()
            return
        popup.show_near(self.settings_btn)

    def _ensure_settings_popup(self):
        if self._settings_popup is not None:
            return self._settings_popup
        from components.common.feature_code_dialog import prompt_feature_code
        from components.common.sidebar_settings_popup import SidebarSettingsPopup

        host = self.parent if isinstance(self.parent, QWidget) else self.window()

        def _open_feature_code() -> None:
            unlocked_labels: list[str] = []

            def _on_submit(code: str) -> bool:
                from components.common.feature_code_store import (
                    format_unlocked_tab_labels,
                    unlock_by_feature_code,
                )

                unlocked = unlock_by_feature_code(code)
                if not unlocked:
                    return False
                self.apply_feature_visibility()
                unlocked_labels.append(format_unlocked_tab_labels(unlocked))
                return True

            prompt_feature_code(host, on_submit=_on_submit)
            if unlocked_labels:
                from components.confirm_dialog import ConfirmDialog

                ConfirmDialog.show_info(
                    host,
                    title="功能已解锁",
                    message=f"已解锁：{unlocked_labels[0]}",
                    auto_close=True,
                )

        def _set_xiaotai_enabled(enabled: bool) -> None:
            setter = getattr(host, "set_xiaotai_feature_enabled", None)
            if callable(setter):
                setter(bool(enabled))

        def _set_close_to_tray(enabled: bool) -> None:
            tray = getattr(host, "_tray_manager", None)
            if tray is not None and hasattr(tray, "set_close_to_tray"):
                tray.set_close_to_tray(bool(enabled))
                return
            from utils.system_tray_manager import save_close_to_tray

            save_close_to_tray(bool(enabled))

        self._settings_popup = SidebarSettingsPopup(
            tutorial_url=_TUTORIAL_WIKI_URL,
            feishu_update_url=_FEISHU_UPDATE_URL,
            on_feature_code=_open_feature_code,
            on_xiaotai_enabled=_set_xiaotai_enabled,
            on_close_to_tray=_set_close_to_tray,
            parent=None,
        )
        return self._settings_popup

    def apply_feature_visibility(self) -> None:
        """按功能码解锁状态显示/隐藏侧栏入口（MQTT 始终可见）。"""
        from components.common.feature_code_store import is_tab_unlocked

        mapping = (
            ("mqtt", getattr(self, "mqtt_icon", None)),
            ("alm", getattr(self, "alm_icon", None)),
            ("perf", getattr(self, "perf_icon", None)),
            ("bi", getattr(self, "bi_icon", None)),
            ("test_mgmt", getattr(self, "test_mgmt_icon", None)),
        )
        for tab_id, icon in mapping:
            if icon is None:
                continue
            icon.setVisible(is_tab_unlocked(tab_id))

    def apply_theme(self) -> None:
        from utils.style_manager import global_style_manager
        from utils.theme_palette import text_muted

        self.setStyleSheet(global_style_manager.get_style("window", "sidebar"))
        settings_btn = getattr(self, "settings_btn", None)
        if settings_btn is not None:
            settings_btn.apply_theme()
        popup = getattr(self, "_settings_popup", None)
        if popup is not None and popup.isVisible():
            popup.apply_theme()

        self.version_label.setStyleSheet(f"""
            color: {text_muted()};
            font-size: 10px;
            background: transparent;
        """)

        for icon in (
            self.mqtt_icon,
            self.alm_icon,
            self.perf_icon,
            self.bi_icon,
            getattr(self, "test_mgmt_icon", None),
        ):
            if icon is not None:
                icon.apply_theme()
        self._sync_nav_icon_emphasis()

    _NAV_ICON_ATTRS = (
        "mqtt_icon",
        "alm_icon",
        "perf_icon",
        "bi_icon",
        "test_mgmt_icon",
    )

    def _sync_nav_icon_emphasis(self) -> None:
        """Active workspace tab: full-color icon; others grey/muted."""
        for attr in self._NAV_ICON_ATTRS:
            btn = getattr(self, attr, None)
            if btn is not None and hasattr(btn, "set_nav_emphasis"):
                btn.set_nav_emphasis(btn.isChecked())
    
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

    def set_perf_icon_clicked_callback(self, callback):
        """设置页面性能图标点击回调。"""
        self.event_manager.set_perf_icon_clicked_callback(callback)

    def set_alm_icon_clicked_callback(self, callback):
        """设置 ALM 图标点击回调。"""
        self.event_manager.set_alm_icon_clicked_callback(callback)

    def set_bi_icon_clicked_callback(self, callback):
        """设置 BI 图标点击回调。"""
        self.event_manager.set_bi_icon_clicked_callback(callback)

    def set_test_mgmt_icon_clicked_callback(self, callback):
        """设置测试管理图标点击回调。"""
        self.event_manager.set_test_mgmt_icon_clicked_callback(callback)

    def set_active_button(self, button_type):
        """设置激活的侧栏入口。"""
        mqtt = getattr(self, "mqtt_icon", None)
        alm = getattr(self, "alm_icon", None)
        perf = getattr(self, "perf_icon", None)
        bi = getattr(self, "bi_icon", None)
        test_mgmt = getattr(self, "test_mgmt_icon", None)
        if mqtt is not None:
            mqtt.setChecked(button_type == "mqtt")
        if alm is not None:
            alm.setChecked(button_type == "alm")
        if perf is not None:
            perf.setChecked(button_type == "perf")
        if bi is not None:
            bi.setChecked(button_type == "bi")
        if test_mgmt is not None:
            test_mgmt.setChecked(button_type == "test_mgmt")
        self._sync_nav_icon_emphasis()

    def cleanup(self):
        """
        清理所有资源
        """
        try:
            global_logger.debug("开始清理Sidebar资源")

            popup = getattr(self, "_settings_popup", None)
            if popup is not None:
                try:
                    popup.close()
                    popup.deleteLater()
                except Exception:
                    pass
                self._settings_popup = None

            for attr in (
                "menu_btn",
                "mqtt_icon",
                "alm_icon",
                "perf_icon",
                "bi_icon",
                "test_mgmt_icon",
                "settings_btn",
            ):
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
            self.version_label = None
            
            global_logger.debug("Sidebar资源清理完成")
        except Exception as e:
            global_logger.error(f"清理Sidebar资源失败: {e}")