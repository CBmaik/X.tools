from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QLabel, QPushButton, QSizePolicy
from PyQt6.QtCore import Qt, QTimer
from components.status_bar_detail_popup import ClickableStatusLabel, set_status_bar_detail
from utils.mqtt import global_mqtt_manager
from utils.log import LogContainerFactory
from utils.log.log_panel_visibility import attach_log_panel_visibility, sync_log_toggle_ui
from utils.logger import global_logger
from utils.style_manager import global_style_manager
from utils.qt_scale import scaled, status_bar_height
from utils.tab_page_switcher import TabPageSwitcher


class TabPageCreator(QWidget):
    """标签页页面创建器，负责页面容器初始化、标签页页面创建和状态栏管理"""

    def __init__(self, parent=None, tooltip=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        self.log_container_manager = LogContainerFactory(parent)

    @staticmethod
    def _yield_create_pages() -> None:
        """创建页签 UI 时让出事件循环，避免 spinner / 窗口假死。"""
        from PyQt6.QtCore import QEventLoop
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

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
                mqtt_page, other_page, mqtt_form, mqtt_main_content, mqtt_config_title = parent.page_manager.create_pages(page_data['title'])
                global_logger.debug(f"create_pages_chunk phase=pages tab={tab_title}")
                self._yield_create_pages()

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

                # 先挂占位，日志面板延后到下一帧创建（减轻首次进页签卡顿）
                log_stub = QWidget(tab_container)
                log_stub.setObjectName("MqttLogStub")
                log_stub.setVisible(False)
                log_stub.setMaximumHeight(0)
                main_splitter.addWidget(pages_container)
                main_splitter.addWidget(log_stub)
                main_splitter.setStretchFactor(0, 1)
                main_splitter.setStretchFactor(1, 0)
                main_splitter.setSizes([1000, 0])
                page_data['log_container'] = log_stub
                page_data['log_panel_ready'] = False

                from utils.splitter_hover_filter import SplitterHandleHoverFilter
                page_data['splitter_hover_filter'] = SplitterHandleHoverFilter(main_splitter, vertical=True)

                tab_layout.addWidget(main_splitter)

                _log_split_max_height = 16777215

                status_bar, status_widgets = self._create_status_bar(tab_container)
                page_data["status_bar"] = status_bar
                page_data["log_toggle"] = status_widgets["log_toggle"]
                tab_layout.addWidget(status_bar)

                page_data['main_splitter'] = main_splitter
                page_data['tab_container'] = tab_container
                page_data['tab_container_in_layout'] = False
                page_data['other_page'] = other_page
                page_data['mqtt_page'] = mqtt_page
                page_data['mqtt_form'] = mqtt_form
                page_data['mqtt_main_content'] = mqtt_main_content
                page_data['mqtt_config_title'] = mqtt_config_title
                page_data['connection_duration_label'] = status_widgets["connection_duration_label"]
                page_data['memory_usage_label'] = status_widgets["memory_usage_label"]
                page_data['published_count_label'] = status_widgets["published_count_label"]
                page_data['thread_count_label'] = status_widgets["thread_count_label"]
                page_data['pages_created'] = True
                page_data['_log_ui'] = {
                    "log_toggle": status_widgets["log_toggle"],
                    "log_stub": log_stub,
                    "tab_container": tab_container,
                    "main_splitter": main_splitter,
                    "status_bar": status_bar,
                    "log_split_max_height": _log_split_max_height,
                    "sync_mqtt_timers": _sync_mqtt_timers_local,
                }

                mqtt_status = global_mqtt_manager.get_status(page_data['title'])
                global_logger.debug(f"创建MQTT页面后，状态为: {mqtt_status}")
                show_config = page_data.get('is_mqtt_config_showing', True)
                page_data['is_mqtt_config_showing'] = show_config
                TabPageSwitcher.apply_mqtt_config_visibility(page_data, show_config)
                global_logger.debug(f"create_pages_chunk phase=core_done tab={tab_title}")
                self._yield_create_pages()
                _sync_mqtt_timers_local()

                QTimer.singleShot(
                    0,
                    lambda ti=tab_index, p=parent: self._finish_log_panel_for_tab(ti, p),
                )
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

    def _finish_log_panel_for_tab(self, tab_index, parent) -> None:
        """第二帧：创建真实日志面板并接线（create_pages_chunk phase=log）。"""
        if not (0 <= tab_index < len(parent.tab_pages)):
            return
        page_data = parent.tab_pages[tab_index]
        if page_data.get("log_panel_ready"):
            return
        ui = page_data.get("_log_ui") or {}
        tab_container = ui.get("tab_container")
        main_splitter = ui.get("main_splitter")
        log_stub = ui.get("log_stub")
        log_toggle = ui.get("log_toggle") or page_data.get("log_toggle")
        status_bar = ui.get("status_bar")
        _sync_mqtt_timers_local = ui.get("sync_mqtt_timers")
        _log_split_max_height = ui.get("log_split_max_height", 16777215)
        if not all([tab_container, main_splitter, log_stub, log_toggle, status_bar]):
            return
        tab_title = page_data.get("title", "")
        try:
            log_container = self.log_container_manager.create_log_container(tab_container, page_data)
            stub_idx = main_splitter.indexOf(log_stub)
            if stub_idx >= 0:
                main_splitter.replaceWidget(stub_idx, log_container)
            else:
                main_splitter.addWidget(log_container)
            log_stub.deleteLater()
            log_container.setVisible(False)
            log_container.setMaximumHeight(0)
            main_splitter.setStretchFactor(0, 1)
            main_splitter.setStretchFactor(1, 0)
            main_splitter.setSizes([1000, 0])
            page_data["log_container"] = log_container

            attach_log_panel_visibility(
                page_data=page_data,
                log_container=log_container,
                main_splitter=main_splitter,
                log_toggle=log_toggle,
                log_split_max_height=_log_split_max_height,
                sync_mqtt_timers=_sync_mqtt_timers_local,
                display_manager=self.log_container_manager.display_manager,
            )
            page_data["log_panel_ready"] = True
            page_data.pop("_log_ui", None)
            global_logger.debug(f"create_pages_chunk phase=log tab={tab_title}")
            self._yield_create_pages()
        except Exception as e:
            global_logger.error(f"延迟创建日志面板失败 [{tab_title}]: {e}", exc_info=True)
            try:
                sync_log_toggle_ui(log_toggle, visible=False, ready=False)
            except Exception:
                pass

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

    @staticmethod
    def _create_log_toggle(parent) -> QPushButton:
        toggle = QPushButton("日志", parent)
        toggle.setObjectName("MqttLogToggle")
        toggle.setFlat(True)
        toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        toggle.setFixedHeight(scaled(22, parent, minimum=20))
        toggle.setEnabled(False)
        toggle.setToolTip("显示日志面板")
        toggle.setProperty("logVisible", False)
        style = global_style_manager.get_style("mqtt_page", "log_status_toggle")
        if style:
            toggle.setStyleSheet(style)
        sync_log_toggle_ui(toggle, visible=False, ready=False)
        return toggle

    def _create_status_bar(self, parent):
        """创建状态栏；中间为轻量日志开关。"""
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

        connection = self._add_status_label(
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

        memory = self._add_status_label(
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

        status_bar_layout.addStretch(1)
        log_toggle = self._create_log_toggle(status_bar)
        status_bar_layout.addWidget(
            log_toggle, 0, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
        )
        status_bar_layout.addStretch(1)

        published = self._add_status_label(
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

        thread = self._add_status_label(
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

        return status_bar, {
            "connection_duration_label": connection,
            "memory_usage_label": memory,
            "log_toggle": log_toggle,
            "published_count_label": published,
            "thread_count_label": thread,
        }

    def cleanup(self):
        try:
            if self.log_container_manager:
                self.log_container_manager.cleanup()
            self.log_container_manager = None
        except Exception:
            pass
