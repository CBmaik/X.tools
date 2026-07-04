from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QLabel, QPushButton, QSizePolicy
from PyQt6.QtCore import Qt, QPoint, QTimer
from components.status_bar_detail_popup import ClickableStatusLabel, set_status_bar_detail
from utils.mqtt import global_mqtt_manager
from utils.log import LogContainerFactory
from utils.logger import global_logger
from utils.style_manager import global_style_manager
from utils.qt_scale import compute_show_log_toggle_y, scaled, status_bar_height
from utils.tab_page_switcher import TabPageSwitcher

class TabPageCreator(QWidget):
    """标签页页面创建器，负责页面容器初始化、标签页页面创建和状态栏管理"""
    
    def __init__(self, parent=None, tooltip=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        self.log_container_manager = LogContainerFactory(parent)
    
    def init_page_container(self, parent):
        """初始化页面容器，用于存放不同页面"""
        parent.page_container = QWidget(parent)
        parent.page_container.setStyleSheet("background: transparent;")
        parent.layout.addWidget(parent.page_container, 1)
        parent.page_layout = QVBoxLayout(parent.page_container)
        parent.page_layout.setSpacing(0)
        parent.page_layout.setContentsMargins(4, 0, 4, 4)  # 调整顶部内边距为0，确保与页签下方间距一致
    
    def create_pages_for_tab(self, tab_index, parent):
        """为指定标签页创建页面实例"""
        page_data = parent.tab_pages[tab_index]
        tab_title = page_data['title']

        if not page_data['pages_created'] and not page_data['is_loading']:
            # 设置加载状态
            page_data['is_loading'] = True

            def _sync_mqtt_timers_local():
                from utils.log.update.log_update_manager import LogUpdateManager
                from utils.mqtt.mqtt_status_manager import MqttStatusManager

                main_window = getattr(parent, "main_window", None)
                if main_window is not None:
                    LogUpdateManager.sync_from_main_window(main_window)
                    MqttStatusManager.sync_from_main_window(main_window)
                else:
                    LogUpdateManager.sync_tab_log_timers(
                        parent.tab_pages,
                        tab_index,
                        workspace_visible=True,
                    )
            
            try:
                mqtt_status = global_mqtt_manager.get_status(tab_title)
                global_logger.debug(f"保存MQTT连接状态: {mqtt_status}")
                
                # 创建 MQTT 页面
                global_logger.debug(f"为页签 {tab_title} 创建MQTT页面")
                mqtt_page, other_page, mqtt_form = parent.page_manager.create_pages(page_data['title'])
                
                # 创建页签专属的容器，包含页面和状态栏
                tab_container = QWidget(parent.page_container)
                tab_container.setStyleSheet("background: transparent;")
                tab_layout = QVBoxLayout(tab_container)
                tab_layout.setSpacing(0)
                tab_layout.setContentsMargins(0, 0, 0, 0)
                
                # 创建垂直分割器，用于实现可拖动调整大小
                main_splitter = QSplitter(Qt.Orientation.Vertical, tab_container)
                from utils.theme_palette import splitter_handle_stylesheet

                main_splitter.setStyleSheet(splitter_handle_stylesheet(vertical=True))
                
                # 创建页面容器，用于存放页面
                pages_container = QWidget(tab_container)
                pages_container.setStyleSheet("background: transparent;")
                pages_layout = QVBoxLayout(pages_container)
                pages_layout.setSpacing(0)
                pages_layout.setContentsMargins(0, 0, 0, 0)
                
                pages_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

                pages_layout.addWidget(mqtt_page)
                pages_layout.addWidget(other_page)
                page_data['pages_container'] = pages_container
                
                # 创建日志容器
                log_container = self.log_container_manager.create_log_container(tab_container, page_data)
                
                # 将组件添加到分割器
                main_splitter.addWidget(pages_container)
                main_splitter.addWidget(log_container)
                
                # 设置日志容器初始状态为隐藏
                log_container.setVisible(False)
                log_container.setMaximumHeight(0)
                main_splitter.setStretchFactor(0, 1)
                main_splitter.setStretchFactor(1, 0)
                
                # 设置初始大小：页面区域占满空间，log容器完全收起
                main_splitter.setSizes([1000, 0])

                # 分割线 handle 延迟高亮：使用可复用过滤器
                from utils.splitter_hover_filter import SplitterHandleHoverFilter
                page_data['splitter_hover_filter'] = SplitterHandleHoverFilter(main_splitter, vertical=True)

                # 将分割器添加到页签容器布局
                tab_layout.addWidget(main_splitter)
                
                # 创建页签专属状态栏
                _log_toggle_pill_style = global_style_manager.get_style(
                    'mqtt_page', 'log_toggle_pill'
                )
                _log_split_max_height = 16777215

                show_log_label = QPushButton("显示日志", tab_container)
                show_log_label.setObjectName("MqttLogTogglePill")
                show_log_label.setFlat(True)
                show_log_label.setStyleSheet(_log_toggle_pill_style)
                show_log_label.setCursor(Qt.CursorShape.PointingHandCursor)
                show_log_label.adjustSize()

                hide_log_label = QPushButton("隐藏日志", tab_container)
                hide_log_label.setObjectName("MqttLogTogglePill")
                hide_log_label.setFlat(True)
                hide_log_label.setStyleSheet(_log_toggle_pill_style)
                hide_log_label.setCursor(Qt.CursorShape.PointingHandCursor)
                hide_log_label.adjustSize()
                hide_log_label.hide()

                status_bar = self._create_status_bar(tab_container)
                page_data["status_bar"] = status_bar
                tab_layout.addWidget(status_bar)

                def position_show_log_label():
                    if show_log_label.isHidden():
                        return
                    show_log_label.adjustSize()
                    margin = scaled(6, tab_container)
                    if status_bar.isVisible():
                        bar_top = status_bar.mapTo(tab_container, QPoint(0, 0)).y()
                        y = bar_top - show_log_label.height() - margin
                    else:
                        y = compute_show_log_toggle_y(
                            container_height=tab_container.height(),
                            label_height=show_log_label.height(),
                            status_bar_height_px=status_bar_height(tab_container),
                            margin=margin,
                        )
                    x = (tab_container.width() - show_log_label.width()) // 2
                    show_log_label.move(max(0, x), max(0, y))
                    show_log_label.raise_()

                def position_hide_log_label():
                    if not hide_log_label.isVisible() or not log_container.isVisible():
                        return
                    top_left = log_container.mapTo(tab_container, QPoint(0, 0))
                    x = top_left.x() + (log_container.width() - hide_log_label.width()) // 2
                    y = top_left.y() - hide_log_label.height() - scaled(4, tab_container)
                    hide_log_label.move(max(0, x), y)
                    hide_log_label.raise_()

                def reveal_show_log_control():
                    hide_log_label.hide()
                    show_log_label.show()
                    QTimer.singleShot(0, position_show_log_label)

                def conceal_show_log_control():
                    show_log_label.hide()
                    hide_log_label.show()
                    QTimer.singleShot(0, position_hide_log_label)

                def collapse_log_splitter():
                    log_container.setMaximumHeight(0)
                    main_splitter.setSizes([100000, 0])

                def expand_log_splitter():
                    log_container.setMaximumHeight(_log_split_max_height)
                    main_splitter.setSizes([800, 200])

                def on_show_log_clicked():
                    log_container.setMaximumHeight(_log_split_max_height)
                    original_log_container_set_visible(True)
                    expand_log_splitter()
                    conceal_show_log_control()
                    from utils.mqtt.mqtt_message_handler import global_tab_logs_manager
                    tab_title = page_data['title']
                    global_tab_logs_manager.enable_logging(tab_title)
                    from utils.log.log_memory_guard import register_log_page

                    register_log_page(page_data)
                    page_data['is_log_container_visible'] = True
                    _sync_mqtt_timers_local()

                    from utils.log.log_refresh_coordinator import on_log_container_shown

                    on_log_container_shown(
                        page_data,
                        self.log_container_manager.display_manager,
                    )

                    global_logger.info(f"显示日志容器: {tab_title}")

                original_log_container_set_visible = log_container.setVisible
                _log_panel_hide_guard = {"active": False}

                def hide_log_panel():
                    if _log_panel_hide_guard["active"] or not log_container.isVisible():
                        return
                    _log_panel_hide_guard["active"] = True
                    try:
                        original_log_container_set_visible(False)
                        on_log_container_hidden()
                    finally:
                        _log_panel_hide_guard["active"] = False

                show_log_label.clicked.connect(on_show_log_clicked)
                hide_log_label.clicked.connect(hide_log_panel)

                def on_log_container_hidden():
                    if not page_data.get("is_log_container_visible", False):
                        reveal_show_log_control()
                        collapse_log_splitter()
                        return
                    reveal_show_log_control()
                    from utils.mqtt.mqtt_message_handler import global_tab_logs_manager
                    from utils.log.log_memory_guard import release_tab_log_ui_memory, unregister_log_page
                    from utils.log.log_refresh_coordinator import on_log_container_hidden
                    tab_title = page_data['title']
                    on_log_container_hidden(page_data)
                    global_tab_logs_manager.disable_logging(tab_title)
                    release_tab_log_ui_memory(page_data, clear_backing=True)
                    unregister_log_page(page_data)
                    collapse_log_splitter()
                    page_data['is_log_container_visible'] = False
                    _sync_mqtt_timers_local()
                    global_logger.info(f"隐藏日志容器: {tab_title}")

                def custom_log_container_hide():
                    hide_log_panel()

                def custom_log_container_set_visible(visible):
                    if visible:
                        original_log_container_set_visible(True)
                        return
                    hide_log_panel()

                log_container.hide = custom_log_container_hide
                log_container.setVisible = custom_log_container_set_visible
                page_data['log_container_visibility_hooked'] = True

                def on_splitter_moved():
                    if hide_log_label.isVisible():
                        position_hide_log_label()

                main_splitter.splitterMoved.connect(on_splitter_moved)

                original_resize_event = tab_container.resizeEvent

                def custom_resize_event(event):
                    if original_resize_event:
                        original_resize_event(event)
                    if show_log_label.isVisible():
                        position_show_log_label()
                    if hide_log_label.isVisible():
                        position_hide_log_label()

                tab_container.resizeEvent = custom_resize_event
                QTimer.singleShot(0, position_show_log_label)
                
                # 保存引用到page_data中，以便外部访问
                page_data['main_splitter'] = main_splitter
                
                # 更新页面数据
                page_data['tab_container'] = tab_container
                page_data['tab_container_in_layout'] = False
                page_data['other_page'] = other_page
                page_data['pages_created'] = True
                
                page_data['mqtt_page'] = mqtt_page
                page_data['mqtt_form'] = mqtt_form
                page_data['connection_duration_label'] = status_bar.layout().itemAt(0).widget()
                page_data['memory_usage_label'] = status_bar.layout().itemAt(2).widget()
                page_data['published_count_label'] = status_bar.layout().itemAt(4).widget()
                page_data['thread_count_label'] = status_bar.layout().itemAt(6).widget()

                mqtt_status = global_mqtt_manager.get_status(page_data['title'])
                global_logger.debug(f"创建MQTT页面后，状态为: {mqtt_status}")
                show_config = page_data.get('is_mqtt_config_showing', True)
                page_data['is_mqtt_config_showing'] = show_config
                TabPageSwitcher.apply_mqtt_config_visibility(page_data, show_config)
                global_logger.debug(f"MQTT页面创建完成: {tab_title}")
                _sync_mqtt_timers_local()
            except Exception as exc:
                from utils.observability import collect_runtime_context, format_observability_suffix

                ctx = collect_runtime_context()
                global_logger.error(
                    f"页签 {tab_title} 页面创建失败: {exc} | {format_observability_suffix(ctx)}",
                    exc_info=True,
                )
                page_data['pages_created'] = False
                try:
                    from components.confirm_dialog import ConfirmDialog

                    ConfirmDialog.show_error(
                        parent,
                        "页面创建失败",
                        f"页签「{tab_title}」创建失败：{exc}",
                    )
                except Exception:
                    if self.tooltip:
                        self.tooltip.show_tooltip(
                            f"页签创建失败: {exc}", status="error", duration=4000
                        )
            finally:
                # 无论是否成功，都重置加载状态
                page_data['is_loading'] = False
                global_logger.debug(f"页签 {tab_title} 页面创建完成，加载状态重置")
        
        if page_data.get('tab_container'):
            if not page_data.get('tab_container_in_layout'):
                parent.page_layout.addWidget(page_data['tab_container'])
                page_data['tab_container_in_layout'] = True
                global_logger.debug(f"页签容器已添加到布局: {tab_title}")
    
    @staticmethod
    def _add_status_separator(layout, parent):
        from utils.theme_styles import status_bar_separator_stylesheet

        sep = QLabel("|")
        sep.setObjectName("StatusBarSeparator")
        sep.setStyleSheet(status_bar_separator_stylesheet())
        layout.addWidget(sep)

    @staticmethod
    def _add_status_label(layout, parent, text, object_name, stylesheet, alignment, detail_html):
        label = ClickableStatusLabel(text)
        label.setObjectName(object_name)
        label.setCursor(Qt.CursorShape.PointingHandCursor)
        label.setStyleSheet(stylesheet)
        label.setAlignment(alignment)
        set_status_bar_detail(label, detail_html)
        layout.addWidget(label)
        return label

    def _create_status_bar(self, parent):
        """创建状态栏（优化版：可读性与易用性增强）"""
        from utils.theme_styles import (
            status_bar_container_stylesheet,
            status_bar_muted_label_stylesheet,
            status_bar_primary_label_stylesheet,
            status_bar_secondary_label_stylesheet,
        )

        status_bar = QWidget(parent)
        status_bar.setObjectName("MqttStatusBar")
        status_bar.setStyleSheet(status_bar_container_stylesheet())
        status_bar.setFixedHeight(status_bar_height(parent))
        status_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        status_bar_layout = QHBoxLayout(status_bar)
        status_bar_layout.setSpacing(scaled(16, parent))
        status_bar_layout.setContentsMargins(scaled(12, parent), 0, scaled(12, parent), 0)

        align_left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        align_right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

        self._add_status_label(
            status_bar_layout,
            parent,
            "⏱ 00:00:00",
            "StatusBarPrimary",
            status_bar_primary_label_stylesheet(),
            align_left,
            "<div style='font-size:11px;'>"
            "<b>⏱ 连接时长</b><br>"
            "当前值：00:00:00<br>"
            "格式：时:分:秒<br>"
            "<i style='color:#888;'>每3秒自动更新</i>"
            "</div>",
        )
        self._add_status_separator(status_bar_layout, parent)

        self._add_status_label(
            status_bar_layout,
            parent,
            "💾 0.0MB (0.0%)",
            "StatusBarSecondary",
            status_bar_secondary_label_stylesheet(),
            align_left,
            "<div style='font-size:11px;'>"
            "<b>💾 内存使用</b><br>"
            "RSS物理内存：0.0 MB<br>"
            "系统占比：0.0%<br>"
            "进程PID：N/A<br>"
            "<i style='color:#888;'>每15秒自动更新</i><br>"
            "<br>"
            "<span style='color:#51cf66;'>● 正常</span> &lt;60%<br>"
            "<span style='color:#ffa94d;'>● 警告</span> 60-80%<br>"
            "<span style='color:#ff6b6b;'>● 危险</span> &gt;80%"
            "</div>",
        )

        status_bar_layout.addStretch()

        self._add_status_label(
            status_bar_layout,
            parent,
            "↑ 0 ↓ 0",
            "StatusBarSecondary",
            status_bar_secondary_label_stylesheet(),
            align_right,
            "<div style='font-size:11px;'>"
            "<b>📊 消息统计</b><br>"
            "↑ 已发布：0 条<br>"
            "↓ 已接收：0 条<br>"
            "<i style='color:#888;'>每5秒自动更新</i>"
            "</div>",
        )
        self._add_status_separator(status_bar_layout, parent)

        self._add_status_label(
            status_bar_layout,
            parent,
            "🧵 0/0",
            "StatusBarMuted",
            status_bar_muted_label_stylesheet(),
            align_right,
            "<div style='font-size:11px;'>"
            "<b>🧵 线程池状态</b><br>"
            "活跃线程：0 / 最大线程：0<br>"
            "<i style='color:#888;'>每15秒自动更新</i><br>"
            "<br>"
            "<span style='color:#999999;'>● 正常</span> 负载 &lt;80%<br>"
            "<span style='color:#ffa94d;'>● 高负载</span> 负载 ≥80%"
            "</div>",
        )

        return status_bar
    
    def cleanup(self):
        try:
            if self.log_container_manager:
                self.log_container_manager.cleanup()
            self.log_container_manager = None
        except Exception:
            pass