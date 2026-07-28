from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
)
from PyQt6.QtCore import QEvent, Qt, QTimer, QObject
from PyQt6.QtGui import QFontMetrics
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
        self._settings_button_spacers: dict = {}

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
            on_batch_update_points_clicked=self.import_export_manager.handle_batch_update_points,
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
        from utils.left_container.layout_constants import (
            LEFT_TOP_BAR_GAP_BELOW,
            LEFT_TOP_BAR_HEIGHT,
            left_top_bar_margins,
        )

        self.settings_button_container.setFixedHeight(LEFT_TOP_BAR_HEIGHT)

        settings_button_layout = QHBoxLayout(self.settings_button_container)
        settings_button_layout.setSpacing(0)
        # 与收起侧栏展开钮让位：左 34 / 上 0（见 layout_constants.left_top_bar_margins）
        settings_button_layout.setContentsMargins(*left_top_bar_margins())

        # X.tools 品牌芯片：点击切换更新日志（原独立 UpdateLog 按钮入口已合并至此）
        from utils.theme_styles import xtools_brand_chip_stylesheet, xtools_workspace_brand_html

        self.xtools_label = QLabel(
            xtools_workspace_brand_html("mqtt"), self.settings_button_container
        )
        self.xtools_label.setFixedSize(72, 28)
        self.xtools_label.setStyleSheet(xtools_brand_chip_stylesheet())
        self.xtools_label.setTextFormat(Qt.TextFormat.RichText)
        self.xtools_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.xtools_label.setToolTip("更新日志")
        self.xtools_label.mousePressEvent = self._on_xtools_label_mouse_press
        settings_button_layout.addWidget(self.xtools_label)
        settings_button_layout.addStretch(1)

        # 收起右侧后居中：当前页签胶囊（状态点 + 截断标题）
        self._init_current_tab_pill(settings_button_layout)

        settings_button_layout.addStretch(1)

        # 展开态：网关 / 订阅 / 连接 / 配置
        self.settings_actions_host = QWidget(self.settings_button_container)
        self.settings_actions_host.setStyleSheet("background: transparent;")
        actions_layout = QHBoxLayout(self.settings_actions_host)
        actions_layout.setSpacing(0)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        settings_button_layout.addWidget(
            self.settings_actions_host, 0, Qt.AlignmentFlag.AlignVCenter
        )

        # 收起右侧容器后：连接 MQTT / 展开 / 最小化 / 关闭（固定宽度，不被胶囊挤压）
        self.collapsed_chrome_host = QWidget(self.settings_button_container)
        self.collapsed_chrome_host.setObjectName("CollapsedChromeHost")
        self.collapsed_chrome_host.setStyleSheet("background: transparent;")
        self.collapsed_chrome_host.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        chrome_layout = QHBoxLayout(self.collapsed_chrome_host)
        chrome_layout.setSpacing(0)
        chrome_layout.setContentsMargins(4, 0, 0, 0)  # 与页签胶囊留出间隙
        settings_button_layout.addWidget(
            self.collapsed_chrome_host, 0, Qt.AlignmentFlag.AlignVCenter
        )
        self.collapsed_chrome_host.hide()

        # 设置布局垂直对齐方式为顶部
        settings_button_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        # 设置按钮容器的大小策略，确保宽度充满左侧容器
        self.settings_button_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.settings_button_container.installEventFilter(self._settings_bar_resize_filter())

        # 将设置按钮容器添加到左侧垂直布局，并设置对齐方式为顶部
        left_layout.addWidget(self.settings_button_container, alignment=Qt.AlignmentFlag.AlignTop)

        # 顶栏与下方内容间距（与 LEFT_TOP_BAR_GAP_BELOW 一致）
        spacer = QWidget(self.left_container)
        spacer.setFixedHeight(LEFT_TOP_BAR_GAP_BELOW)
        spacer.setStyleSheet("background: transparent;")
        left_layout.addWidget(spacer)
    
    def _init_current_tab_pill(self, settings_button_layout: QHBoxLayout) -> None:
        from utils.theme_styles import collapsed_tab_pill_stylesheet

        self._TAB_PILL_PAD_H = 8  # 与页签栏 contentsMargins 左右一致
        self._TAB_PILL_DOT = 8
        self._TAB_PILL_GAP = 4
        self._TAB_PILL_MIN_W = 64
        self._TAB_PILL_MAX_W = 200

        self.current_tab_pill = QPushButton(self.settings_button_container)
        self.current_tab_pill.setObjectName("CollapsedTabPill")
        self.current_tab_pill.setFixedHeight(28)
        self.current_tab_pill.setMinimumWidth(self._TAB_PILL_MIN_W)
        self.current_tab_pill.setMaximumWidth(self._TAB_PILL_MAX_W)
        # Maximum：窄顶栏时优先让出空间给右侧窗控，避免重叠
        self.current_tab_pill.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
        )
        self.current_tab_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.current_tab_pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.current_tab_pill.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.current_tab_pill.setStyleSheet(collapsed_tab_pill_stylesheet())
        self.current_tab_pill.clicked.connect(self.show_current_tab_menu)

        # 与页签栏一致：左右 8、圆点与标题间距 4
        pill_layout = QHBoxLayout(self.current_tab_pill)
        pill_layout.setContentsMargins(self._TAB_PILL_PAD_H, 0, self._TAB_PILL_PAD_H, 0)
        pill_layout.setSpacing(self._TAB_PILL_GAP)

        self._tab_pill_dot = QLabel(self.current_tab_pill)
        self._tab_pill_dot.setFixedSize(8, 8)
        self._tab_pill_dot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._tab_pill_dot.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        pill_layout.addWidget(self._tab_pill_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self._tab_pill_title = QLabel(self.current_tab_pill)
        self._tab_pill_title.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        self._tab_pill_title.setAlignment(
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        )
        pill_layout.addWidget(self._tab_pill_title, 1, Qt.AlignmentFlag.AlignVCenter)

        self._tab_pill_full_title = ""
        settings_button_layout.addWidget(
            self.current_tab_pill, 0, Qt.AlignmentFlag.AlignVCenter
        )
        self.current_tab_pill.hide()

    def _settings_bar_resize_filter(self) -> QObject:
        """顶栏宽度变化时重算页签胶囊，避免与窗控重叠。"""
        existing = getattr(self, "_settings_bar_filter", None)
        if existing is not None:
            return existing

        manager = self

        class _Filter(QObject):
            def eventFilter(self, watched, event):  # noqa: N802
                if event.type() == QEvent.Type.Resize:
                    pill = getattr(manager, "current_tab_pill", None)
                    if pill is not None and pill.isVisible():
                        manager.refresh_current_tab_pill()
                return False

        self._settings_bar_filter = _Filter(self.settings_button_container)
        return self._settings_bar_filter

    def set_collapsed_tab_pill_visible(self, visible: bool) -> None:
        pill = getattr(self, "current_tab_pill", None)
        if pill is None:
            return
        if visible:
            pill.show()
            # 等 chrome 入列后再按可用宽度布局
            QTimer.singleShot(0, self.refresh_current_tab_pill)
        else:
            pill.hide()

    def _tab_pill_slot_width(self) -> int:
        """顶栏中留给页签胶囊的最大可用宽度（品牌与窗控之间）。"""
        from utils.left_container.layout_constants import (
            LEFT_TOP_BAR_MARGIN_LEFT,
            LEFT_TOP_BAR_MARGIN_RIGHT,
        )

        container = getattr(self, "settings_button_container", None)
        if container is None:
            return getattr(self, "_TAB_PILL_MAX_W", 200)

        layout = container.layout()
        margins = layout.contentsMargins() if layout is not None else None
        ml = margins.left() if margins is not None else LEFT_TOP_BAR_MARGIN_LEFT
        mr = margins.right() if margins is not None else LEFT_TOP_BAR_MARGIN_RIGHT

        brand = getattr(self, "xtools_label", None)
        brand_w = brand.width() if brand is not None else 72

        chrome = getattr(self, "collapsed_chrome_host", None)
        chrome_w = 0
        if chrome is not None and chrome.isVisible():
            chrome_w = max(chrome.sizeHint().width(), chrome.minimumSizeHint().width())
            if chrome_w <= 0:
                chrome_w = chrome.width()

        # 两侧 stretch 区各保留少量间隙，避免贴死
        gap = 8
        avail = container.width() - ml - mr - brand_w - chrome_w - gap * 2
        min_w = getattr(self, "_TAB_PILL_MIN_W", 64)
        max_w = getattr(self, "_TAB_PILL_MAX_W", 200)
        return max(min_w, min(max_w, avail))

    def refresh_current_tab_pill(self) -> None:
        """刷新收起态页签胶囊：按内容扩展，但不超过顶栏可用宽度。"""
        pill = getattr(self, "current_tab_pill", None)
        title_label = getattr(self, "_tab_pill_title", None)
        dot = getattr(self, "_tab_pill_dot", None)
        if pill is None or title_label is None or dot is None:
            return

        title = get_active_tab_title(self.tab_manager) or "无页签"
        self._tab_pill_full_title = title
        # 收起态点击即弹出菜单，不再挂悬停长标题提示（避免遮挡下拉）
        pill.setToolTip("")

        pad = getattr(self, "_TAB_PILL_PAD_H", 8)
        gap = getattr(self, "_TAB_PILL_GAP", 4)
        dot_w = getattr(self, "_TAB_PILL_DOT", 8)
        min_w = getattr(self, "_TAB_PILL_MIN_W", 64)
        slot_w = self._tab_pill_slot_width()

        from utils.qt_font_utils import ensure_positive_point_size

        metrics = QFontMetrics(ensure_positive_point_size(title_label.font(), default_pt=10))
        text_w = metrics.horizontalAdvance(title)
        content_w = pad * 2 + dot_w + gap + text_w + 2
        width = max(min_w, min(slot_w, content_w))
        pill.setFixedWidth(width)

        avail = max(24, width - pad * 2 - dot_w - gap)
        title_label.setText(
            metrics.elidedText(title, Qt.TextElideMode.ElideRight, avail)
        )

        from utils.mqtt import MqttConnectionStatus, global_mqtt_manager
        from utils.mqtt_status_colors import mqtt_status_indicator_stylesheet

        status = MqttConnectionStatus.DISCONNECTED
        try:
            if title and title != "无页签":
                status = global_mqtt_manager.get_status(title)
        except Exception:
            pass
        dot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        dot.setStyleSheet(mqtt_status_indicator_stylesheet(status))
        tip = {
            MqttConnectionStatus.DISCONNECTED: "未连接",
            MqttConnectionStatus.CONNECTING: "连接中",
            MqttConnectionStatus.RECONNECTING: "重连中",
            MqttConnectionStatus.CONNECTED: "已连接",
            MqttConnectionStatus.FAILED: "连接失败",
        }.get(status, "未知")
        dot.setToolTip(f"MQTT状态：{tip}")

    def show_current_tab_menu(self) -> None:
        """弹出全部页签列表（含 MQTT 状态），点击切换；限制在主窗口内。"""
        pill = getattr(self, "current_tab_pill", None)
        if pill is None or not pill.isVisible():
            return
        tm = self.tab_manager
        if tm is None:
            return

        from components.collapsed_tab_switch_menu import (
            build_collapsed_tab_switch_menu,
            hide_hover_tooltips,
        )
        from utils.mqtt import global_mqtt_manager

        hide_hover_tooltips()
        pill.setToolTip("")

        pages = list(getattr(tm, "tab_pages", None) or [])
        active = int(getattr(tm, "active_tab_index", -1))

        def _switch(i: int) -> None:
            click = getattr(tm, "on_tab_clicked", None)
            if callable(click):
                click(i)

        def _status(title: str):
            return global_mqtt_manager.get_status(title)

        menu = build_collapsed_tab_switch_menu(
            pill,
            pages=pages,
            active_index=active,
            on_switch=_switch,
            get_status=_status,
        )
        # 锚定在胶囊下方，并向左对齐胶囊；宽度不足时 clamp 回窗口内
        pos = pill.mapToGlobal(pill.rect().bottomLeft())
        clamp_host = self.main_window or pill.window()
        menu.show_at(pos, clamp_to=clamp_host, restyle=False)

    def setup_callbacks(self):
        """设置回调函数"""
        # 设置设备卡片点击回调
        self.file_list_manager.set_file_clicked_callback(self.file_list_manager.handle_file_card_clicked)
        
        # 连接设备列表更新信号
        if self.file_list_manager and self.file_list_manager.get_file_card_list():
            file_card_list = self.file_list_manager.get_file_card_list()
            file_card_list.files_updated.connect(self.update_file_count_indicator)

        tm = self.tab_manager
        if tm is not None and hasattr(tm, "tab_changed"):
            try:
                tm.tab_changed.connect(self._on_tab_changed_refresh_pill)
            except Exception:
                pass

    def _on_tab_changed_refresh_pill(self, _title: str = "") -> None:
        pill = getattr(self, "current_tab_pill", None)
        if pill is not None and pill.isVisible():
            self.refresh_current_tab_pill()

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
        """添加设置按钮到展开态动作区（settings_actions_host）。"""
        host = getattr(self, "settings_actions_host", None) or self.settings_button_container
        layout = host.layout()
        spacer = QWidget(host)
        spacer.setFixedWidth(5)
        spacer.setStyleSheet("background: transparent;")
        layout.addWidget(spacer)
        layout.addWidget(button)
        self._settings_button_spacers[button] = spacer

    def detach_settings_button(self, button) -> None:
        """从动作区移除按钮及其前导间距（不销毁）。"""
        host = getattr(self, "settings_actions_host", None)
        layout = host.layout() if host is not None else None
        if layout is None or button is None:
            return
        spacer = self._settings_button_spacers.pop(button, None)
        idx = layout.indexOf(button)
        if idx >= 0:
            layout.takeAt(idx)
        if spacer is not None:
            sidx = layout.indexOf(spacer)
            if sidx >= 0:
                layout.takeAt(sidx)
            spacer.setParent(None)
            spacer.deleteLater()

    def attach_settings_button_before(self, button, before_button) -> None:
        """将按钮（带 5px 间距）插回动作区，置于 before_button 之前。"""
        host = getattr(self, "settings_actions_host", None)
        layout = host.layout() if host is not None else None
        if layout is None or button is None:
            return
        if layout.indexOf(button) >= 0 or button in self._settings_button_spacers:
            self.detach_settings_button(button)

        insert_at = layout.count()
        if before_button is not None:
            spacer_before = self._settings_button_spacers.get(before_button)
            if spacer_before is not None:
                sidx = layout.indexOf(spacer_before)
                if sidx >= 0:
                    insert_at = sidx
            else:
                bidx = layout.indexOf(before_button)
                if bidx >= 0:
                    insert_at = bidx

        spacer = QWidget(host)
        spacer.setFixedWidth(5)
        spacer.setStyleSheet("background: transparent;")
        layout.insertWidget(insert_at, spacer)
        layout.insertWidget(insert_at + 1, button)
        self._settings_button_spacers[button] = spacer
    
    def get_left_container(self):
        """获取左侧容器"""
        return self.left_container

    def apply_theme(self) -> None:
        from utils.style_manager import global_style_manager
        from utils.theme_styles import (
            collapsed_tab_pill_stylesheet,
            xtools_brand_chip_stylesheet,
            xtools_workspace_brand_html,
        )

        if self.left_container is not None:
            self.left_container.setStyleSheet(
                global_style_manager.get_style("window", "left_container")
            )
        label = getattr(self, "xtools_label", None)
        if label is not None:
            label.setText(xtools_workspace_brand_html("mqtt"))
            label.setStyleSheet(xtools_brand_chip_stylesheet())
        pill = getattr(self, "current_tab_pill", None)
        if pill is not None:
            pill.setStyleSheet(collapsed_tab_pill_stylesheet())
            if pill.isVisible():
                self.refresh_current_tab_pill()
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
    
    def _on_xtools_label_mouse_press(self, event):
        """品牌芯片点击：左键切换更新日志。"""
        try:
            if event is not None and event.button() == Qt.MouseButton.LeftButton:
                self.on_update_log_clicked()
                event.accept()
                return
        except Exception as e:
            global_logger.debug(f"品牌芯片点击处理失败: {e}")
        try:
            QLabel.mousePressEvent(self.xtools_label, event)
        except Exception:
            pass

    def on_update_log_clicked(self):
        """切换更新日志弹窗（由 X.tools 品牌芯片触发；状态由 UpdateLogManager 维护）。"""
        if self.update_log_manager is None:
            return
        if self.update_log_manager.is_update_log_showing:
            self.update_log_manager.hide_update_log()
        else:
            self.update_log_manager.show_update_log()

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
