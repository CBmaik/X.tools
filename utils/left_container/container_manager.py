from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy
from PyQt6.QtCore import Qt, QTimer
from components.file_list_container import FileListContainer
from components.mqtt_custom_message_panel import MqttCustomMessagePanel
from components.publish_control import PublishControl
from utils.style_manager import global_style_manager
from utils.left_container.file_list_manager import FileListManager
from utils.left_container.import_export_manager import ImportExportManager
from utils.left_container.update_log_manager import UpdateLogManager
from utils.left_container.layout_constants import LEFT_GAP_BELOW_SEARCH
from utils.tab_helper import get_active_tab_title
from utils.logger import global_logger


class LeftContainerManager:
    """左侧容器：设备列表、发布控制与子管理器协调。"""
    
    def __init__(self, main_window, tooltip, tab_manager):
        self.main_window = main_window
        self.tooltip = tooltip
        self.tab_manager = tab_manager
        self.left_container = None
        self.file_list_container = None
        self.file_card_list = None
        self.publish_control = None
        self.mqtt_custom_message_panel = None
        self._mqtt_send_panel_expanded = False
        self._window_shown = False
        self._pending_mqtt_tab = None
        self._displayed_mqtt_tab = None
        from utils.runtime_tuning import left_container_mqtt_file_load_debounce_ms

        self._mqtt_file_load_debounce_ms = left_container_mqtt_file_load_debounce_ms()
        self._mqtt_file_load_timer = QTimer()
        self._mqtt_file_load_timer.setSingleShot(True)
        self._incremental_load_pending = False
        self._mqtt_file_load_timer.timeout.connect(self._flush_pending_mqtt_file_load)

        # 初始化各个子管理器
        self.file_list_manager = FileListManager(self, main_window, tooltip, tab_manager)
        self.import_export_manager = ImportExportManager(self, main_window, tab_manager)
        self.update_log_manager = UpdateLogManager(main_window)
        
        # 初始化左侧容器
        self.init_left_container()
        
        # 初始化组件
        self.init_components()
        
        # 设置回调函数
        self.setup_callbacks()
    
    def init_left_container(self):
        """初始化左侧容器"""
        self.left_container = QWidget(self.main_window)
        self.left_container.setAutoFillBackground(False)
        self.left_container.setStyleSheet(global_style_manager.get_style('window', 'left_container'))
    
    def init_components(self):
        """初始化左侧容器的组件"""
        # 左侧容器布局
        left_layout = QVBoxLayout(self.left_container)
        left_layout.setSpacing(0)
        left_layout.setContentsMargins(0, 0, 0, 0)
        
        # 添加设置按钮容器
        self.init_settings_button_container(left_layout)
        
        # 添加设备列表功能容器
        self.file_list_container = FileListContainer(
            self.left_container,
            on_add_file_clicked=self.file_list_manager.handle_add_device_clicked,
            on_export_file_clicked=self.import_export_manager.handle_export_file,
            on_import_file_clicked=self.import_export_manager.handle_import_file,
            on_search=self.on_search,
            on_send_toggle=self.toggle_mqtt_send_panel,
        )
        left_layout.addWidget(self.file_list_container)
        
        # 设备列表 / 自定义报文面板间距
        self.list_area_spacer = QWidget(self.left_container)
        self.list_area_spacer.setFixedHeight(LEFT_GAP_BELOW_SEARCH)
        self.list_area_spacer.setStyleSheet("background: transparent;")
        left_layout.addWidget(self.list_area_spacer)
        
        # 初始化文件卡片列表
        self.file_card_list = self.file_list_manager.get_file_card_list()
        left_layout.addWidget(self.file_card_list, 1)

        # 自定义 MQTT 报文面板（默认收起，展开时替代设备列表区域）
        self.mqtt_custom_message_panel = MqttCustomMessagePanel(
            self.left_container,
            tab_manager=self.tab_manager,
            tooltip=self.tooltip,
        )
        self.mqtt_custom_message_panel.hide()
        left_layout.addWidget(self.mqtt_custom_message_panel, 1)
        
        # 添加发布控制容器
        self.publish_control = PublishControl(self.left_container, tooltip=self.tooltip, tab_manager=self.tab_manager)
        left_layout.addWidget(self.publish_control)
    
    def init_settings_button_container(self, left_layout):
        """初始化设置按钮容器"""
        # 设置按钮容器
        self.settings_button_container = QWidget(self.left_container)
        self.settings_button_container.setStyleSheet("background: transparent;")
        # 设置容器固定高度，确保按钮靠上显示
        self.settings_button_container.setFixedHeight(38)
        
        settings_button_layout = QHBoxLayout(self.settings_button_container)
        settings_button_layout.setSpacing(0)
        # 设置内容边距，上为0px（向上移动4px），左为34px，右为4px，其余为0
        settings_button_layout.setContentsMargins(34, 0, 4, 0)
        
        # 添加 X.tools 标签
        from utils.theme_styles import xtools_brand_chip_stylesheet, xtools_workspace_brand_html

        self.xtools_label = QLabel(
            xtools_workspace_brand_html("mqtt"), self.settings_button_container
        )
        self.xtools_label.setFixedSize(70, 26)  # 增加宽度以容纳不同长度的文本
        self.xtools_label.setStyleSheet(xtools_brand_chip_stylesheet())
        self.xtools_label.setTextFormat(Qt.TextFormat.RichText)
        # 设置为静态文本，不响应任何点击操作
        self.xtools_label.setCursor(Qt.CursorShape.ArrowCursor)
        self.xtools_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        settings_button_layout.addWidget(self.xtools_label)
        
        # 添加5px间距，将UpdateLog按钮往右移动
        update_log_spacer = QWidget(self.settings_button_container)
        update_log_spacer.setFixedWidth(5)
        update_log_spacer.setStyleSheet("background: transparent;")
        settings_button_layout.addWidget(update_log_spacer)
        
        # 添加UpdateLog图标按钮
        from components.custom_button import IconButton
        self.update_log_icon = IconButton(self.settings_button_container, icon_path="creatives/UpdateLog.svg", style_category="button", style_name="settings")
        self.update_log_icon.setFixedSize(15, 15)  # 设置按钮大小为15x15像素
        self.update_log_icon.set_icon_size(15, 15)  # 设置图标大小为15x15像素
        self.update_log_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_log_icon.setToolTip("更新日志")
        # 连接点击事件
        self.update_log_icon.clicked.connect(self.on_update_log_clicked)
        settings_button_layout.addWidget(self.update_log_icon)
        settings_button_layout.addStretch(1)
        
        # 设置布局垂直对齐方式为顶部
        settings_button_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        
        # 设置按钮容器的大小策略，确保宽度充满左侧容器
        self.settings_button_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        
        # 将设置按钮容器添加到左侧垂直布局，并设置对齐方式为顶部
        left_layout.addWidget(self.settings_button_container, alignment=Qt.AlignmentFlag.AlignTop)
        
        # 添加5px高度的间距widget（减少10px，使文件列表功能容器往上移动）
        spacer = QWidget(self.left_container)
        spacer.setFixedHeight(5)
        spacer.setStyleSheet("background: transparent;")
        left_layout.addWidget(spacer)
    
    def setup_callbacks(self):
        """设置回调函数"""
        # 设置设备卡片点击回调
        self.file_list_manager.set_file_clicked_callback(self.file_list_manager.handle_file_card_clicked)
        
        # 连接设备列表更新信号
        if self.file_list_manager and self.file_list_manager.get_file_card_list():
            file_card_list = self.file_list_manager.get_file_card_list()
            file_card_list.files_updated.connect(self.update_file_count_indicator)

    def mark_window_shown(self):
        """主窗口首次显示后触发：允许在首屏之后加载文件列表。"""
        if self._window_shown:
            return
        self._window_shown = True
        if not self._pending_mqtt_tab:
            self._pending_mqtt_tab = get_active_tab_title(self.tab_manager)
        if self._pending_mqtt_tab:
            self._mqtt_file_load_timer.start(0)

    def schedule_incremental_file_load(self, tab_title: str) -> None:
        """opt=8 批量同步：debounce 合并，不 reset 卡片池。"""
        if not tab_title:
            return
        self._pending_mqtt_tab = tab_title
        self._incremental_load_pending = True
        if not self._window_shown:
            return
        self._mqtt_file_load_timer.start(self._mqtt_file_load_debounce_ms)

    def schedule_mqtt_file_load(self, tab_title, *, immediate: bool = False, force: bool = False):
        """去抖合并短时重复请求；页签切换时 immediate=True 立即刷新；force=True 强制重载。"""
        if not tab_title:
            return
        self._pending_mqtt_tab = tab_title
        if force:
            self._displayed_mqtt_tab = None
        if not self._window_shown:
            return
        delay_ms = 0 if immediate else self._mqtt_file_load_debounce_ms
        self._mqtt_file_load_timer.start(delay_ms)

    def _flush_pending_mqtt_file_load(self):
        if not self._window_shown:
            return
        active_title = get_active_tab_title(self.tab_manager)
        tab_title = active_title or self._pending_mqtt_tab
        if not tab_title:
            return
        incremental = self._incremental_load_pending
        self._pending_mqtt_tab = None
        self._incremental_load_pending = False
        if (
            not incremental
            and tab_title == self._displayed_mqtt_tab
            and self.file_card_list is not None
            and getattr(self.file_card_list.data_manager, "current_update_tab", None) == tab_title
        ):
            return
        self._displayed_mqtt_tab = tab_title
        if self.file_card_list and self.file_card_list.data_manager:
            self.file_card_list.data_manager.load_files(
                tab_title, incremental=incremental
            )
        else:
            self.file_list_manager.update_files(tab_title)
        if self.mqtt_custom_message_panel and self._mqtt_send_panel_expanded:
            self.mqtt_custom_message_panel.refresh_topic_from_config()
        self.update_file_count_indicator()

    @staticmethod
    def refresh_gateway_prefix_for_tab(tab_title: str, file_card_list) -> None:
        """刷新可见设备卡片的 Vega/Echo 网关前缀。"""
        if not tab_title or not file_card_list:
            return
        for widget in file_card_list.item_widgets.values():
            if hasattr(widget, "refresh_gateway_prefix_for_tab"):
                widget.refresh_gateway_prefix_for_tab(tab_title)
    
    def toggle_mqtt_send_panel(self):
        """展开/收起自定义 MQTT 报文区域（与设备列表互斥显示）。"""
        if self._mqtt_send_panel_expanded:
            self._collapse_mqtt_send_panel()
        else:
            self._expand_mqtt_send_panel()

    def _expand_mqtt_send_panel(self):
        self._mqtt_send_panel_expanded = True
        if self.file_card_list:
            self.file_card_list.hide()
        if self.publish_control:
            self.publish_control.hide()
        if self.mqtt_custom_message_panel:
            self.mqtt_custom_message_panel.refresh_topic_from_config()
            self.mqtt_custom_message_panel.show()
        if self.file_list_container:
            self.file_list_container.set_send_panel_active(True)

    def _collapse_mqtt_send_panel(self):
        self._mqtt_send_panel_expanded = False
        if self.mqtt_custom_message_panel:
            self.mqtt_custom_message_panel.hide()
        if self.file_card_list:
            self.file_card_list.show()
        if self.publish_control:
            self.publish_control.show()
        if self.file_list_container:
            self.file_list_container.set_send_panel_active(False)

    def update_files_on_tab_change(self, tab_title, page_type='mqtt', *, immediate: bool = True, force: bool = False):
        """页签切换时更新设备列表（默认立即刷新，避免 debounce 期间仍显示旧页签）。"""
        if not tab_title:
            return
        if page_type != 'mqtt':
            return
        if self.file_list_container:
            self.file_list_container.show()
            self.file_list_container.clear_search()
        if self.file_card_list:
            self.file_card_list.data_manager._last_filter_text = ""
        active_title = get_active_tab_title(self.tab_manager) or tab_title
        if self.file_card_list and active_title != self._displayed_mqtt_tab:
            self.file_card_list.reset_for_tab_switch(active_title)
        self.schedule_mqtt_file_load(active_title, immediate=immediate, force=force)
        if immediate:
            self.update_file_count_indicator()

    def add_settings_button(self, button):
        """添加设置按钮到设置按钮容器"""
        # 添加5px间距
        spacer = QWidget(self.settings_button_container)
        spacer.setFixedWidth(5)
        spacer.setStyleSheet("background: transparent;")
        self.settings_button_container.layout().addWidget(spacer)
        
        # 添加按钮
        self.settings_button_container.layout().addWidget(button)
    
    def get_left_container(self):
        """获取左侧容器"""
        return self.left_container

    def apply_theme(self) -> None:
        from utils.style_manager import global_style_manager
        from utils.theme_styles import xtools_brand_chip_stylesheet, xtools_workspace_brand_html

        if self.left_container is not None:
            self.left_container.setStyleSheet(
                global_style_manager.get_style("window", "left_container")
            )
        label = getattr(self, "xtools_label", None)
        if label is not None:
            label.setText(xtools_workspace_brand_html("mqtt"))
            label.setStyleSheet(xtools_brand_chip_stylesheet())
        icon = getattr(self, "update_log_icon", None)
        if icon is not None:
            icon.apply_theme()
        for widget in (
            self.file_list_container,
            self.file_card_list,
            self.publish_control,
            self.mqtt_custom_message_panel,
        ):
            if widget is not None:
                widget.apply_theme()

    def update_file_count_indicator(self):
        """更新设备数量指示器"""
        if self.file_list_container and self.file_list_manager:
            file_count = self.file_list_manager.get_file_count()
            self.file_list_container.update_file_count(file_count)

    def on_search(self, search_text):
        """搜索事件处理"""
        if self.file_card_list:
            self.file_card_list.filter_files(search_text)
    
    def on_update_log_clicked(self):
        """更新日志按钮点击事件，切换更新日志的显示/隐藏"""
        # 检查当前更新日志是否显示
        if self.update_log_manager.is_update_log_showing:
            # 隐藏更新日志
            self.update_log_manager.hide_update_log()
        else:
            # 显示更新日志
            self.update_log_manager.show_update_log()
        # 切换显示状态
        self.update_log_manager.is_update_log_showing = not self.update_log_manager.is_update_log_showing

    def _cleanup_manager(self, attr: str, label: str) -> None:
        manager = getattr(self, attr, None)
        if not manager:
            return
        try:
            manager.cleanup()
        except Exception as e:
            global_logger.error(f"清理{label}失败: {e}")
        finally:
            setattr(self, attr, None)

    def _delete_widget(self, attr: str) -> None:
        widget = getattr(self, attr, None)
        if not widget:
            return
        try:
            widget.deleteLater()
        except Exception:
            pass
        setattr(self, attr, None)

    def cleanup(self):
        try:
            global_logger.debug("开始清理LeftContainerManager资源")

            for attr, label in (
                ("file_list_manager", "FileListManager"),
                ("import_export_manager", "ImportExportManager"),
                ("update_log_manager", "UpdateLogManager"),
                ("publish_control", "PublishControl"),
            ):
                self._cleanup_manager(attr, label)

            for attr in (
                "file_list_container",
                "file_card_list",
                "mqtt_custom_message_panel",
                "left_container",
            ):
                self._delete_widget(attr)

            self.main_window = None
            self.tooltip = None
            self.tab_manager = None

            global_logger.debug("LeftContainerManager资源清理完成")
        except Exception as e:
            global_logger.error(f"清理LeftContainerManager资源失败: {e}")
