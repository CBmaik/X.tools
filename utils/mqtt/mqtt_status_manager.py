from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog
from .mqtt_enums import MqttConnectionStatus
from .mqtt_manager import global_mqtt_manager
from components.custom_button import IconButton
from utils.state_manager import StateManager
from utils.style_manager import global_style_manager
from utils.memory_monitor import global_memory_monitor
from utils.thread_manager import global_thread_manager
from utils.mqtt_engine.worker_pool import global_mqtt_worker_pool
from utils.tab_helper import get_active_tab_page, get_active_tab_title, is_active_tab_title
from utils.mqtt.subscribe_write_map_utils import subscribe_config_from_dict
from utils.logger import global_logger

class MqttStatusManager(StateManager):
    """
    MQTT状态管理器，专门负责MQTT状态的管理
    - 处理MQTT连接状态变化
    - 更新MQTT状态按钮
    - 协调MQTT相关的UI更新
    - 管理MQTT状态与页签的关联
    """

    _SETTINGS_TEXT_BTN_W = 44
    _SETTINGS_TEXT_BTN_H = 26
    
    def __init__(self, main_window, tab_manager, left_container_manager):
        # 初始状态
        initial_state = {
            'mqtt_status': MqttConnectionStatus.DISCONNECTED,
            'current_tab_title': ''
        }
        # 调用父类构造函数
        super().__init__(initial_state)
        
        self.main_window = main_window
        self.tab_manager = tab_manager
        self.left_container_manager = left_container_manager
        self.mqtt_status_btn = None
        self.gateway_icon = None
        self.settings_btn = None
        
        # 连接时长更新定时器
        self.connection_duration_timer = None
        
        # 初始化MQTT状态按钮
        self.init_mqtt_buttons()
        
        # 连接MQTT状态变化信号
        self.connect_mqtt_signals()
        
        # 连接按钮点击事件
        self.connect_button_signals()
        
        # 初始化连接时长定时器
        self.init_connection_duration_timer()
        
        # 初始化MQTT状态按钮状态
        self.init_mqtt_status_btn()
        
        # 连接页签切换信号
        if self.tab_manager:
            self.tab_manager.tab_changed.connect(self.update_mqtt_status_on_tab_change)
    
    def init_mqtt_buttons(self):
        """初始化MQTT相关按钮"""
        # 创建Gateway文本按钮
        from components.custom_button import CustomButton
        self.gateway_icon = CustomButton(self.left_container_manager.settings_button_container, text="网关", style_category="button", style_name="settings_text_button")
        self.gateway_icon.setFixedSize(self._SETTINGS_TEXT_BTN_W, self._SETTINGS_TEXT_BTN_H)
        self.gateway_icon.setToolTip("网关")
        
        # 创建订阅文本按钮
        self.subscribe_icon = CustomButton(self.left_container_manager.settings_button_container, text="订阅", style_category="button", style_name="settings_text_button")
        self.subscribe_icon.setFixedSize(self._SETTINGS_TEXT_BTN_W, self._SETTINGS_TEXT_BTN_H)
        self.subscribe_icon.setToolTip("订阅")
        
        # 创建MQTT状态切换按钮
        self.mqtt_status_btn = IconButton(self.left_container_manager.settings_button_container, icon_path="Connect.svg")
        self.mqtt_status_btn.setFixedSize(30, 30)
        self.mqtt_status_btn.set_icon_size(18, 18)  # 设置图标大小为18x18
        self.mqtt_status_btn.setStyleSheet(global_style_manager.get_style('button', 'settings'))
        self.mqtt_status_btn.setToolTip("连接MQTT")
        
        # 创建设置按钮（文字按钮）
        from components.custom_button import CustomButton
        self.settings_btn = CustomButton(self.left_container_manager.settings_button_container, text="配置", style_category="button", style_name="settings_text_button")
        self.settings_btn.setFixedSize(self._SETTINGS_TEXT_BTN_W, self._SETTINGS_TEXT_BTN_H)
        self.settings_btn.setToolTip("MQTT配置")
        
        # 确保所有按钮具有相同的光标背景
        self.gateway_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        self.subscribe_icon.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mqtt_status_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 将按钮添加到设置按钮容器
        self.left_container_manager.add_settings_button(self.gateway_icon)
        self.left_container_manager.add_settings_button(self.subscribe_icon)
        self.left_container_manager.add_settings_button(self.mqtt_status_btn)
        self.left_container_manager.add_settings_button(self.settings_btn)

        # 若右侧容器已收起，补齐左上角收起态 chrome（MQTT 按钮创建较晚）
        mw = getattr(self.left_container_manager, "main_window", None)
        rpc = getattr(mw, "right_panel_collapse_manager", None) if mw is not None else None
        refresh = getattr(rpc, "refresh_collapsed_chrome", None) if rpc is not None else None
        if callable(refresh):
            refresh()

    def init_connection_duration_timer(self):
        """初始化分层定时器"""
        from PyQt6.QtCore import QTimer

        # 高频定时器（连接时长）- 保持3秒
        self.connection_duration_timer = QTimer()
        self.connection_duration_timer.setInterval(3000)
        self.connection_duration_timer.timeout.connect(self._update_high_frequency_items)

        # 中频定时器（消息计数）- 改为5秒
        self.medium_frequency_timer = QTimer()
        self.medium_frequency_timer.setInterval(5000)
        self.medium_frequency_timer.timeout.connect(self._update_medium_frequency_items)

        # 低频定时器（内存、线程池、批处理）- 改为15秒
        self.low_frequency_timer = QTimer()
        self.low_frequency_timer.setInterval(15000)
        self.low_frequency_timer.timeout.connect(self._update_low_frequency_items)

        # 由 sync_status_timers / sync_from_main_window 统一启停，不在此自动 start

    def _status_timers(self):
        return (
            getattr(self, "connection_duration_timer", None),
            getattr(self, "medium_frequency_timer", None),
            getattr(self, "low_frequency_timer", None),
        )

    def sync_status_timers(
        self,
        *,
        workspace_visible: bool = True,
        app_active: bool = True,
    ) -> None:
        """仅 MQTT 工作区可见且应用前台时运行状态栏定时器，其余暂停以降 CPU。"""
        should_run = workspace_visible and app_active
        any_started = False
        for timer in self._status_timers():
            if timer is None:
                continue
            try:
                if should_run:
                    if not timer.isActive():
                        timer.start()
                        any_started = True
                else:
                    timer.stop()
            except RuntimeError:
                pass
        if any_started:
            try:
                self.update_connection_duration()
            except Exception:
                pass

    @staticmethod
    def sync_from_main_window(main_window) -> None:
        """根据主窗口可见性与工作区同步 MQTT 状态栏定时器。"""
        if main_window is None:
            return
        mgr = getattr(main_window, "mqtt_status_manager", None)
        if mgr is None:
            return
        app_active = (
            getattr(main_window, "_is_alive", True)
            and main_window.isVisible()
            and not main_window.isMinimized()
        )
        workspace_visible = app_active
        mgr.sync_status_timers(
            workspace_visible=workspace_visible,
            app_active=app_active,
        )
    
    def connect_mqtt_signals(self):
        from utils.logger import global_logger
        for signal_name, handler in (
            ('connection_status_changed', self.on_mqtt_status_changed),
            ('file_list_updated', self.on_file_list_updated),
            ('devices_created', self.on_devices_created),
            ('opt3_device_card_highlight', self.on_opt3_device_card_highlight),
        ):
            try:
                getattr(global_mqtt_manager, signal_name).connect(handler)
            except RuntimeError as e:
                global_logger.warning(f"连接MQTT管理器信号失败: {e}")
    
    def connect_button_signals(self):
        """连接按钮点击事件"""
        # 连接MQTT状态按钮点击事件
        self.mqtt_status_btn.clicked.connect(self.on_mqtt_status_btn_clicked)
        
        # 添加设置按钮点击事件
        self.settings_btn.clicked.connect(self.toggle_mqtt_config)
        
        # 添加网关图标点击事件
        self.gateway_icon.clicked.connect(self.toggle_gateway_container)
        
        # 添加订阅图标点击事件
        self.subscribe_icon.clicked.connect(self.show_subscribe_settings_dialog)
    
    def init_mqtt_status_btn(self):
        """初始化MQTT状态按钮状态"""
        try:
            tab_title = get_active_tab_title(self.tab_manager)
            if tab_title:
                self.update_mqtt_status_btn(global_mqtt_manager.get_status(tab_title))
        except Exception:
            pass
    
    def on_mqtt_status_changed(self, tab_title, status):
        """处理MQTT连接状态变化"""
        try:
            from utils.logger import global_logger, debug_log

            is_active_tab = is_active_tab_title(self.tab_manager, tab_title)
            debug_log(
                f"MQTT状态变化详情: 页签={tab_title}, 状态={status}, "
                f"是否活动页签={is_active_tab}"
            )

            # 记录状态变化（合并为一条简洁的INFO日志）
            global_logger.info(f"MQTT状态{'【活动页签】' if is_active_tab else '【非活动页签】'}变化: {tab_title} -> {status}")

            # 如果是当前活动页签的状态变化，更新UI
            if is_active_tab:
                debug_log(f"更新当前活动页签的MQTT状态: {status}")
                # 更新状态
                self.set_state('mqtt_status', status)
                self.set_state('current_tab_title', tab_title)
                # 更新按钮
                self.update_mqtt_status_btn(status)
                # 更新连接时长显示
                self.update_connection_duration()
                # 收起态顶栏页签胶囊圆点
                lcm = self.left_container_manager
                pill = getattr(lcm, "current_tab_pill", None) if lcm is not None else None
                if pill is not None and pill.isVisible():
                    refresh = getattr(lcm, "refresh_current_tab_pill", None)
                    if callable(refresh):
                        refresh()

            tab_state_manager = getattr(self.tab_manager, 'tab_state_manager', None)
            if tab_state_manager:
                debug_log(f"更新页签状态指示器: 页签={tab_title}, 状态={status}")
                tab_state_manager.on_mqtt_status_changed(
                    tab_title, status, self.tab_manager.tab_pages, self.tab_manager.status_indicators
                )
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"处理MQTT状态变化失败: {e}", exc_info=True)
    
    def _update_high_frequency_items(self):
        """高频更新项（3秒）：仅更新连接时长"""
        try:
            page_data = get_active_tab_page(self.tab_manager)
            if not page_data:
                return
            current_tab_title = page_data.get('title', '')
            if not current_tab_title:
                return

            duration_seconds = global_mqtt_manager.get_connection_duration(current_tab_title)
            hours = duration_seconds // 3600
            minutes = (duration_seconds % 3600) // 60
            seconds = duration_seconds % 60
            duration_str = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

            connection_duration_label = page_data.get('connection_duration_label')
            if connection_duration_label:
                new_text = f"⏱ {duration_str}"
                if connection_duration_label.text() != new_text:
                    connection_duration_label.setText(new_text)
                    from components.status_bar_detail_popup import set_status_bar_detail

                    set_status_bar_detail(
                        connection_duration_label,
                        f"<div style='font-size:11px;'>"
                        f"<b>⏱ 连接时长</b><br>"
                        f"当前值：{duration_str}<br>"
                        f"格式：时:分:秒<br>"
                        f"<i style='color:#888;'>每3秒自动更新</i>"
                        f"</div>",
                    )
        except Exception:
            pass

    def _update_medium_frequency_items(self):
        """中频更新项（5秒）：更新已发布/已接收消息数"""
        try:
            page_data = get_active_tab_page(self.tab_manager)
            if not page_data:
                return
            current_tab_title = page_data.get('title', '')
            if not current_tab_title:
                return

            published_count_label = page_data.get('published_count_label')
            if published_count_label:
                published_count = global_mqtt_manager.get_published_count(current_tab_title)
                received_count = global_mqtt_manager.get_received_count(current_tab_title)

                new_text = f"↑ {published_count} ↓ {received_count}"
                if published_count_label.text() != new_text:
                    published_count_label.setText(new_text)
                    from components.status_bar_detail_popup import set_status_bar_detail

                    set_status_bar_detail(
                        published_count_label,
                        f"<div style='font-size:11px;'>"
                        f"<b>📊 消息统计</b><br>"
                        f"↑ 已发布：{published_count} 条<br>"
                        f"↓ 已接收：{received_count} 条<br>"
                        f"<i style='color:#888;'>每5秒自动更新</i>"
                        f"</div>",
                    )
        except Exception:
            pass

    def _update_low_frequency_items(self):
        """低频更新项（15秒）：更新内存、线程池状态"""
        try:
            page_data = get_active_tab_page(self.tab_manager)
            if not page_data:
                return
            if not page_data.get('title', ''):
                return

            memory_usage_label = page_data.get('memory_usage_label')
            if memory_usage_label:
                memory_info = global_memory_monitor.get_current_memory()
                if 'rss_mb' in memory_info and memory_info['rss_mb'] > 0:
                    rss_mb = memory_info['rss_mb']
                    percent = memory_info.get('percent', 0)
                    if rss_mb < 1:
                        mem_str = f"{rss_mb * 1024:.0f}KB"
                    elif rss_mb < 1024:
                        mem_str = f"{rss_mb:.0f}MB"
                    else:
                        mem_str = f"{rss_mb / 1024:.1f}GB"

                    new_text = f"💾 {mem_str} ({percent:.1f}%)"
                    from utils.theme_styles import (
                        status_bar_memory_level_color,
                        status_bar_metric_label_stylesheet,
                    )

                    color = status_bar_memory_level_color(percent)
                    if memory_usage_label.text() != new_text:
                        memory_usage_label.setText(new_text)
                    memory_usage_label.setStyleSheet(
                        status_bar_metric_label_stylesheet(color)
                    )
                    pid = memory_info.get('pid', 'N/A')
                    vms_mb = memory_info.get('vms_mb', 0)
                    from components.status_bar_detail_popup import set_status_bar_detail

                    set_status_bar_detail(
                        memory_usage_label,
                        f"<div style='font-size:11px;'>"
                        f"<b>💾 内存使用</b><br>"
                        f"RSS物理内存：{rss_mb:.1f} MB<br>"
                        f"虚拟内存：{vms_mb:.1f} MB<br>"
                        f"系统占比：{percent:.1f}%<br>"
                        f"进程PID：{pid}<br>"
                        f"<i style='color:#888;'>每15秒自动更新</i><br>"
                        f"<br>"
                        f"<span style='color:#51cf66;'>● 正常</span> &lt;60%<br>"
                        f"<span style='color:#ffa94d;'>● 警告</span> 60-80%<br>"
                        f"<span style='color:#ff6b6b;'>● 危险</span> &gt;80%"
                        f"</div>",
                    )

            thread_count_label = page_data.get('thread_count_label')
            if thread_count_label:
                try:
                    from utils.theme_styles import (
                        status_bar_metric_label_stylesheet,
                        status_bar_muted_label_stylesheet,
                        status_bar_thread_level_color,
                    )

                    if global_thread_manager:
                        thread_status = global_thread_manager.get_thread_pool_status(
                            include_system_load=False
                        )
                        if thread_status and thread_status.get('status') not in ['shutdown', 'deleted']:
                            active_threads = thread_status.get('active_threads', 0)
                            max_threads = thread_status.get('max_threads', 0)
                            new_text = f"🧵 {active_threads}/{max_threads}"

                            load_ratio = (
                                active_threads / max_threads if max_threads > 0 else 0.0
                            )
                            thread_color = status_bar_thread_level_color(load_ratio)

                            if thread_count_label.text() != new_text:
                                thread_count_label.setText(new_text)
                            thread_count_label.setStyleSheet(
                                status_bar_metric_label_stylesheet(thread_color)
                            )
                            load_percent = load_ratio * 100
                            mqtt_pool = global_mqtt_worker_pool.get_status()
                            mqtt_max = mqtt_pool.get('max_workers', 0)
                            mqtt_pending = mqtt_pool.get('pending_tasks', 0)
                            try:
                                from utils.mqtt_engine.io_worker_pool import global_io_worker_pool
                                io_pool = global_io_worker_pool.get_status()
                                io_max = io_pool.get('max_workers', 0)
                                io_pending = io_pool.get('pending_tasks', 0)
                            except Exception:
                                io_max = 0
                                io_pending = 0
                            from components.status_bar_detail_popup import set_status_bar_detail

                            set_status_bar_detail(
                                thread_count_label,
                                f"<div style='font-size:11px;'>"
                                f"<b>🧵 发布线程池</b><br>"
                                f"活跃线程：{active_threads} / 最大线程：{max_threads}<br>"
                                f"负载率：{load_percent:.0f}%<br>"
                                f"<b>📥 MQTT 入站 Worker</b><br>"
                                f"最大 Worker：{mqtt_max}，排队任务：{mqtt_pending}<br>"
                                f"<b>📂 MQTT I/O Worker</b><br>"
                                f"最大 Worker：{io_max}，排队任务：{io_pending}<br>"
                                f"<i style='color:#888;'>每15秒自动更新</i><br>"
                                f"<br>"
                                f"<span style='color:#999999;'>● 正常</span> 负载 &lt;80%<br>"
                                f"<span style='color:#ffa94d;'>● 高负载</span> 负载 ≥80%"
                                f"</div>",
                            )
                        else:
                            new_text = "🧵 N/A"
                            if thread_count_label.text() != new_text:
                                thread_count_label.setText(new_text)
                            thread_count_label.setStyleSheet(
                                status_bar_muted_label_stylesheet()
                            )
                except RuntimeError as e:
                    from utils.logger import global_logger
                    global_logger.warning(f"更新线程数显示失败（Qt对象可能已删除）: {e}")
                    new_text = "🧵 ERR"
                    if thread_count_label.text() != new_text:
                        thread_count_label.setText(new_text)
                except Exception:
                    pass
        except Exception:
            pass

    def update_connection_duration(self):
        """更新连接时长显示（兼容接口，内部调用新版分层方法）"""
        try:
            # 调用三个分层更新方法，确保所有状态栏信息同步刷新
            self._update_high_frequency_items()      # 连接时长（3秒）
            self._update_medium_frequency_items()     # 消息计数（5秒）
            self._update_low_frequency_items()         # 内存/线程池（15秒）
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"状态栏全量更新失败: {e}")
    
    def update_mqtt_status_btn(self, status):
        """根据MQTT连接状态更新按钮图标"""
        try:
            if self.mqtt_status_btn:
                if status == MqttConnectionStatus.DISCONNECTED:
                    self.mqtt_status_btn.update_icon("Connect.svg")
                    self.mqtt_status_btn.setToolTip("连接MQTT")
                elif status in [MqttConnectionStatus.CONNECTING, MqttConnectionStatus.RECONNECTING]:
                    self.mqtt_status_btn.update_icon("Connect.svg")
                    self.mqtt_status_btn.setToolTip("正在连接MQTT...")
                elif status == MqttConnectionStatus.CONNECTED:
                    self.mqtt_status_btn.update_icon("Disconnect.svg")
                    self.mqtt_status_btn.setToolTip("断开MQTT")
                elif status == MqttConnectionStatus.FAILED:
                    self.mqtt_status_btn.update_icon("Connect.svg")
                    self.mqtt_status_btn.setToolTip("连接失败，点击重试")
        except Exception:
            pass
    
    def on_mqtt_status_btn_clicked(self):
        """MQTT状态按钮点击事件处理"""
        try:
            current_tab_title = get_active_tab_title(self.tab_manager)
            if not current_tab_title:
                return

            mqtt_status = self.get_state('mqtt_status')
            if mqtt_status in (MqttConnectionStatus.DISCONNECTED, MqttConnectionStatus.FAILED):
                from .mqtt_config_manager import global_mqtt_config_manager

                ok, err_msg = global_mqtt_config_manager.try_connect_with_stored_config(
                    current_tab_title,
                    global_mqtt_manager,
                    tooltip=self.tab_manager.tooltip if self.tab_manager else None,
                )
                if not ok:
                    if self.tab_manager and getattr(self.tab_manager, 'tooltip', None):
                        try:
                            self.tab_manager.tooltip.show_tooltip(err_msg, status='error')
                        except Exception:
                            pass
            elif mqtt_status == MqttConnectionStatus.CONNECTED:
                global_mqtt_manager.disconnect_tab(current_tab_title)
        except Exception:
            pass
    
    def _sync_settings_btn_from_page(self):
        page_data = get_active_tab_page(self.tab_manager)
        if page_data and 'is_mqtt_config_showing' in page_data:
            self.set_button_active(self.settings_btn, page_data['is_mqtt_config_showing'])
        else:
            self.set_button_active(self.settings_btn, False)

    def toggle_mqtt_config(self):
        """切换当前活动页签的MQTT配置页面的显示/隐藏"""
        try:
            if not self.tab_manager:
                return
            self.tab_manager.tab_page_switcher.toggle_mqtt_config(self.tab_manager)
            self._sync_settings_btn_from_page()
        except Exception:
            pass
    
    def update_mqtt_status_on_tab_change(self, tab_title):
        """页签切换时更新MQTT状态"""
        try:
            # 更新当前页签标题状态
            self.set_state('current_tab_title', tab_title)
            mqtt_status = global_mqtt_manager.get_status(tab_title)
            self.set_state('mqtt_status', mqtt_status)
            self.update_mqtt_status_btn(mqtt_status)
            self.update_connection_duration()
            self._sync_settings_btn_from_page()
        except Exception:
            pass
    
    def toggle_gateway_container(self):
        """显示网关弹窗"""
        try:
            # 导入网关容器弹窗
            from components.gateway_container import GatewayContainer
            # 创建并显示网关弹窗
            gateway_dialog = GatewayContainer(self.main_window)
            gateway_dialog.exec()
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f'显示网关弹窗失败: {e}')
    
    def show_subscribe_settings_dialog(self):
        """显示订阅设置弹窗"""
        try:
            from components.mqtt.subscribe_settings_dialog import SubscribeSettingsDialog
            from utils.logger import global_logger
            
            # 获取当前活动页签的配置数据
            current_config = self._get_current_mqtt_config()
            
            # 创建并显示弹窗
            dialog = SubscribeSettingsDialog(self.main_window, current_config)
            
            if dialog.exec() == QDialog.DialogCode.Accepted:
                # 用户确认，保存配置
                new_config = dialog.get_config_data()
                
                # 保存配置并获取是否成功热更新的结果
                hot_update_success = self._save_subscribe_config(new_config)
                
                # 根据结果显示不同的提示信息
                tooltip = self.left_container_manager.tooltip if self.left_container_manager else None
                if tooltip:
                    if hot_update_success:
                        tooltip.show_tooltip(
                            "✅ 订阅设置已保存并立即生效！",
                            status="success"
                        )
                    else:
                        tooltip.show_tooltip(
                            "⚠️ 订阅设置已保存（将在重连后生效）",
                            status="warning"
                        )
                
                global_logger.info('订阅设置已保存')
            
            # 清理弹窗资源
            dialog.cleanup()
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f'显示订阅设置弹窗失败: {e}')
    
    def _get_current_mqtt_config(self):
        """获取当前活动页签的MQTT配置中的订阅设置（优先从文件读取）"""
        try:
            page_data = get_active_tab_page(self.tab_manager)
            if page_data and 'title' in page_data:
                from utils.config_manager import global_config_manager
                config = global_config_manager.load_config(page_data['title'], default_config={})
                return subscribe_config_from_dict(config)
            return subscribe_config_from_dict()
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f'获取当前MQTT配置失败: {e}')
            return subscribe_config_from_dict()
    
    def _save_subscribe_config(self, config):
        """保存订阅配置（返回是否成功热更新）"""
        hot_update_success = False
        try:
            from utils.logger import global_logger

            page_data = get_active_tab_page(self.tab_manager)
            tab_title = page_data.get('title') if page_data else None
            if page_data:
                mqtt_page = page_data.get('mqtt_page')
                if mqtt_page:
                    mqtt_page.subscribe_config_cache = config.copy()
                    global_logger.info('订阅配置已更新到页签缓存')

            if tab_title:
                from utils.config_manager import global_config_manager
                from utils.tab_config_store import load_tab_config, patch_tab_config

                subscribe_updates = {
                    'subscribe_tip_enabled': config.get('subscribe_tip_enabled', False),
                    'subscribe_tip_type': config.get('subscribe_tip_type', 'tooltip'),
                    'subscribe_topic_config': config.get('subscribe_topic_config', []),
                    'subscribe_write_map_rows': config.get('subscribe_write_map_rows', []),
                }
                patch_tab_config(tab_title, subscribe_updates)
                merged = load_tab_config(tab_title)
                removed_legacy = False
                for _legacy in (
                    'subscribe_write_map_src_tag',
                    'subscribe_write_map_src_val',
                    'subscribe_write_map_dst_tag',
                    'subscribe_write_map_dst_val',
                    'subscribe_reply_enabled',
                    'subscribe_reply_config',
                ):
                    if _legacy in merged:
                        del merged[_legacy]
                        removed_legacy = True
                if removed_legacy:
                    global_config_manager.save_config(tab_title, merged)
                global_logger.info(f'订阅配置已保存到文件: {tab_title}')

            try:
                from utils.mqtt import global_mqtt_manager

                if tab_title:
                    # 通过global_mqtt_manager获取当前运行的MqttClient实例
                    mqtt_client = global_mqtt_manager.get_client(tab_title)
                    
                    if mqtt_client:
                        # 获取完整配置（已在步骤2中保存）
                        from utils.config_manager import global_config_manager
                        full_config = global_config_manager.load_config(tab_title, default_config={})
                        
                        # 获取tooltip实例
                        tooltip = getattr(self.main_window, 'tooltip', None)
                        
                        # 调用MqttClient.update_config()实现真正的热更新
                        mqtt_client.update_config(full_config, tooltip)
                        hot_update_success = True
                        global_logger.info(f'✅ 订阅配置已热更新到运行时实例（无需重连）: {tab_title}')
                    else:
                        global_logger.info(f'MQTT客户端未连接，配置将在下次连接时生效: {tab_title}')

            except Exception as update_e:
                # 热更新失败不影响已保存的配置，只记录警告
                global_logger.warning(f'热更新运行时配置失败（不影响已保存的配置）: {update_e}')

            return hot_update_success

        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f'保存订阅配置失败: {e}')
            return False
    
    def apply_theme(self) -> None:
        """主题切换后刷新 MQTT 工具栏按钮样式。"""
        for button in (
            self.gateway_icon,
            self.subscribe_icon,
            self.mqtt_status_btn,
            self.settings_btn,
        ):
            if button is not None:
                button.apply_theme()
    
    def set_button_active(self, button, is_active):
        """设置按钮的活动状态
        
        Args:
            button: 要设置状态的按钮
            is_active: 是否为活动状态
        """
        if not button:
            return
        
        try:
            # 检查按钮是否为文本按钮（网关或配置按钮）
            if button.style_name == 'settings_text_button':
                if is_active:
                    button.setStyleSheet(global_style_manager.get_style('button', 'settings_text_button_active'))
                else:
                    button.setStyleSheet(global_style_manager.get_style('button', 'settings_text_button'))
            else:
                if is_active:
                    button.setStyleSheet(global_style_manager.get_style('button', 'settings_active'))
                else:
                    button.setStyleSheet(global_style_manager.get_style('button', 'settings'))
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f'设置按钮状态失败: {e}')
    
    def on_file_list_updated(self, tab_title, force_reload=False, incremental=False):
        """处理文件列表更新信号"""
        try:
            from utils.logger import global_logger
            global_logger.info(
                f"收到文件列表更新信号: 页签={tab_title}，"
                f"force_reload={force_reload}，incremental={incremental}"
            )

            if not is_active_tab_title(self.tab_manager, tab_title) or not self.left_container_manager:
                return

            lcm = self.left_container_manager
            if incremental and not force_reload:
                global_logger.info(f"增量刷新设备列表: {tab_title}")
                lcm.schedule_incremental_file_load(tab_title)
            else:
                global_logger.info(f"更新当前活动页签的文件列表: {tab_title}")
                lcm.update_files_on_tab_change(tab_title, force=force_reload)
                if force_reload:
                    self._refresh_tab_gateway_model(tab_title)

        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"处理文件列表更新信号失败: {e}", exc_info=True)

    def on_devices_created(self, tab_title, card_tuples, job_id=0):
        """opt=8 A1 增量设备卡片：分帧追加，禁止全表 load_files。"""
        try:
            from utils.logger import global_logger
            from utils.mqtt.opt8_bulk_sync import is_opt8_job_current

            if not card_tuples:
                return
            if job_id and not is_opt8_job_current(tab_title, int(job_id)):
                global_logger.debug(
                    f"忽略过期 devices_created: tab={tab_title} job_id={job_id}"
                )
                return
            if not is_active_tab_title(self.tab_manager, tab_title):
                return
            lcm = self.left_container_manager
            if lcm is None:
                return
            fl = getattr(lcm, "file_card_list", None)
            dm = getattr(fl, "data_manager", None) if fl is not None else None
            if dm is None:
                return
            if getattr(dm, "tab_title", None) != tab_title:
                dm.tab_title = tab_title
                dm.current_update_tab = tab_title
            dm.append_items_chunked(card_tuples)
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"处理 devices_created 失败: {e}", exc_info=True)

    def _refresh_tab_gateway_model(self, tab_title: str) -> None:
        """按页签 EdgeSync 格式刷新网关设备卡片的 Vega/Echo 前缀。"""
        if not tab_title or not self.left_container_manager:
            return
        fl = getattr(self.left_container_manager, "file_card_list", None)
        if not fl:
            return
        from utils.left_container.container_manager import LeftContainerManager

        LeftContainerManager.refresh_gateway_prefix_for_tab(tab_title, fl)

    def on_opt3_device_card_highlight(self, tab_title, dev_key):
        """opt=3 订阅：按 devKey 对设备卡片做 500ms 亮/500ms 灭闪烁（默认总 10s，仅当前 MQTT 活动页签）。"""
        try:
            from utils.logger import global_logger

            page_data = get_active_tab_page(self.tab_manager)
            is_active_tab = is_active_tab_title(self.tab_manager, tab_title)
            is_mqtt_page = bool(page_data and 'mqtt_page' in page_data)

            if is_active_tab and is_mqtt_page and self.left_container_manager:
                flm = self.left_container_manager.file_list_manager
                if flm:
                    flm.highlight_device_card_by_dev_key(
                        dev_key, blink_total_ms=10000, blink_phase_ms=500
                    )
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"处理opt=3设备卡片高亮失败: {e}", exc_info=True)
    
    def _stop_timer(self, attr: str, label: str) -> None:
        timer = getattr(self, attr, None)
        if not timer:
            return
        try:
            timer.stop()
            try:
                timer.timeout.disconnect()
            except TypeError:
                pass
            try:
                timer.deleteLater()
            except RuntimeError:
                pass
        except Exception as e:
            global_logger.error(f"清理{label}失败: {e}")
        finally:
            setattr(self, attr, None)

    def _disconnect_button(self, attr: str) -> None:
        btn = getattr(self, attr, None)
        if not btn:
            return
        try:
            btn.clicked.disconnect()
        except TypeError:
            pass
        setattr(self, attr, None)

    def cleanup(self):
        """
        清理所有资源
        """
        try:
            global_logger.debug("开始清理MqttStatusManager资源")

            for attr, label in (
                ("connection_duration_timer", "连接时长定时器"),
                ("medium_frequency_timer", "中频更新定时器"),
                ("low_frequency_timer", "低频更新定时器"),
            ):
                self._stop_timer(attr, label)
            
            # 断开MQTT信号连接
            for signal_name, handler in (
                ('connection_status_changed', self.on_mqtt_status_changed),
                ('file_list_updated', self.on_file_list_updated),
                ('devices_created', self.on_devices_created),
                ('opt3_device_card_highlight', self.on_opt3_device_card_highlight),
            ):
                try:
                    getattr(global_mqtt_manager, signal_name).disconnect(handler)
                except TypeError:
                    pass
            
            # 断开页签切换信号
            if self.tab_manager:
                try:
                    self.tab_manager.tab_changed.disconnect(self.update_mqtt_status_on_tab_change)
                except TypeError:
                    pass
            
            for attr in (
                "mqtt_status_btn",
                "settings_btn",
                "gateway_icon",
                "subscribe_icon",
            ):
                self._disconnect_button(attr)
            
            # 清理引用
            self.main_window = None
            self.tab_manager = None
            self.left_container_manager = None
            
            global_logger.debug("MqttStatusManager资源清理完成")
        except Exception as e:
            global_logger.error(f"清理MqttStatusManager资源失败: {e}")
    
