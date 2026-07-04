from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtCore import Qt, QTimer
from utils.style_manager import global_style_manager
from utils.logger import global_logger
from components.custom_button import CustomButton, IconButton
from components.publish_control_abstract import PublishControlAbstract

# 发布模式悬停提示（与 mqtt_publish_manager / 发布控制 UI 行为一致）
_TOOLTIP_MANUAL_MODE = (
    "手动模式\n"
    "• 点击右侧发布按钮开始或停止发布\n"
    "• 按上方间隔（秒）与整分钟设置上报周期\n"
    "• 小数位、起始值、步长用于模拟数据变化"
)
_TOOLTIP_AUTO_MODE = (
    "自动模式\n"
    "• MQTT 连接成功后将自动开始发布\n"
    "• 按各设备测点的上报周期分组调度（上方显示「上报策略」）\n"
    "• 发布按钮不可用；切换为手动后可停止发布"
)
_TOOLTIP_PUBLISH_AUTO_IDLE = "MQTT 连接后将按测点上报策略自动发布（无需点击本按钮）"
_TOOLTIP_PUBLISH_AUTO_ACTIVE = "自动发布中；切换为「手动」后可点击此处停止"
_TOOLTIP_PUBLISH_MANUAL_START = "开始发布"
_TOOLTIP_PUBLISH_MANUAL_STOP = "停止发布"


class PublishControlCore(PublishControlAbstract):
    """发布控制核心逻辑组件"""
    
    def __init__(self, parent=None, tooltip=None, tab_manager=None):
        super().__init__(parent, tooltip, tab_manager)
        
        # 初始化发布状态变量
        self.publish_mode = "自动"
        
        # 初始化UI
        self.init_ui()
        
        # 连接MQTT管理器的发布状态变化信号
        try:
            from utils.mqtt import global_mqtt_manager
            for signal_name, handler in (
                ('publishing_status_changed', self._on_publishing_status_changed),
                ('publish_config_changed', self._on_publish_config_changed),
            ):
                try:
                    getattr(global_mqtt_manager, signal_name).connect(handler)
                except RuntimeError as e:
                    global_logger.warning(f"连接MQTT管理器信号失败: {e}")
        except Exception as e:
            global_logger.warning(f"连接MQTT管理器信号失败: {e}")

        self._stop_publish_timer = QTimer(self)
        self._stop_publish_timer.setInterval(100)
        self._stop_publish_timer.timeout.connect(self._on_stop_publish_wait_tick)
        self._stop_wait_elapsed_ms = 0
        self._stop_wait_tab_data = None
        self._stop_wait_tab_title = None
    
    def init_ui(self):
        """初始化核心UI组件"""
        # 为发布控制容器添加垂直布局
        self.publish_control_layout = QVBoxLayout(self)
        self.publish_control_layout.setSpacing(0)
        self.publish_control_layout.setContentsMargins(0, 0, 0, 0)
        
        # 上方空白间隔
        top_spacer = QWidget(self)
        top_spacer.setFixedHeight(16)
        top_spacer.setStyleSheet("background: transparent;")
        self.publish_control_layout.addWidget(top_spacer)
        
        # 中间空白间隔
        middle_spacer = QWidget(self)
        middle_spacer.setFixedHeight(10)
        middle_spacer.setStyleSheet("background: transparent;")
        self.publish_control_layout.addWidget(middle_spacer)
        
        # 创建横线组件
        self.divider_line = QWidget(self)
        self.divider_line.setFixedHeight(2)
        self.divider_line.setStyleSheet(global_style_manager.get_style('publish_control', 'divider'))
        self.publish_control_layout.addWidget(self.divider_line)
        
        # 创建底部容器，用于放置发布按钮
        self.bottom_container = QWidget(self)
        self.bottom_container.setFixedHeight(60)
        self.bottom_container.setStyleSheet("background: transparent;")
        
        # 底部水平布局
        bottom_layout = QHBoxLayout(self.bottom_container)
        bottom_layout.setSpacing(0)
        bottom_layout.setContentsMargins(15, 0, 15, 16)
        bottom_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        
        # 创建发布模式文本标签
        self.publish_mode_label = QLabel("发布模式:", self.bottom_container)
        self.publish_mode_label.setStyleSheet(global_style_manager.get_style('publish_control', 'mode_label') + " margin-top: 8px;")
        self.publish_mode_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        bottom_layout.addWidget(self.publish_mode_label)
        
        # 创建手动按钮
        self.loop_btn = CustomButton(self.bottom_container, "手动", "button", "loop_interval_left")
        self.loop_btn.setFixedHeight(44)
        self.loop_btn.setCheckable(True)
        self.loop_btn.setChecked(False)
        self.loop_btn.clicked.connect(lambda: self.on_mode_btn_clicked("手动"))
        bottom_layout.addWidget(self.loop_btn)
        
        # 创建自动按钮
        self.interval_btn = CustomButton(self.bottom_container, "自动", "button", "loop_interval_right")
        self.interval_btn.setFixedHeight(44)
        self.interval_btn.setCheckable(True)
        self.interval_btn.setChecked(True)
        self.interval_btn.clicked.connect(lambda: self.on_mode_btn_clicked("自动"))
        bottom_layout.addWidget(self.interval_btn)
        
        # 添加左侧间隔，将按钮推至右侧
        bottom_layout.addStretch(1)
        
        # 创建发布按钮
        self.publish_btn = IconButton(self.bottom_container, "Release.svg", "button", "publish")
        self.publish_btn.setFixedSize(48, 48)
        self.publish_btn.set_icon_size(38, 38)
        self.publish_btn.clicked.connect(self.on_publish_btn_clicked)
        bottom_layout.addWidget(self.publish_btn)
        self._refresh_tooltips()

        # 将底部容器添加到垂直布局
        self.publish_control_layout.addWidget(self.bottom_container)

    def apply_theme(self) -> None:
        """主题切换后刷新发布控制底部区域样式。"""
        sm = global_style_manager
        if getattr(self, "divider_line", None):
            self.divider_line.setStyleSheet(sm.get_style("publish_control", "divider"))
        if getattr(self, "publish_mode_label", None):
            self.publish_mode_label.setStyleSheet(
                sm.get_style("publish_control", "mode_label") + " margin-top: 8px;"
            )
        for btn in (self.loop_btn, self.interval_btn, self.publish_btn):
            if btn is not None:
                btn.apply_theme()

    def _update_mode_button_tooltips(self) -> None:
        if getattr(self, "loop_btn", None):
            self.loop_btn.setToolTip(_TOOLTIP_MANUAL_MODE)
        if getattr(self, "interval_btn", None):
            self.interval_btn.setToolTip(_TOOLTIP_AUTO_MODE)

    def _update_publish_btn_tooltip(self) -> None:
        """按发布模式与发布中状态更新发布/停止按钮悬停文案。"""
        if not getattr(self, "publish_btn", None):
            return
        if self.publish_mode == "自动":
            if self.get_publishing_status():
                self.publish_btn.setToolTip(_TOOLTIP_PUBLISH_AUTO_ACTIVE)
            else:
                self.publish_btn.setToolTip(_TOOLTIP_PUBLISH_AUTO_IDLE)
        elif self.get_publishing_status():
            self.publish_btn.setToolTip(_TOOLTIP_PUBLISH_MANUAL_STOP)
        else:
            self.publish_btn.setToolTip(_TOOLTIP_PUBLISH_MANUAL_START)
        self.publish_btn.setAttribute(
            Qt.WidgetAttribute.WA_AlwaysShowToolTips,
            self.publish_mode == "自动",
        )

    def _refresh_tooltips(self) -> None:
        self._update_mode_button_tooltips()
        self._update_publish_btn_tooltip()

    def on_publish_btn_clicked(self):
        """发布/停止按钮点击事件处理"""
        # 检查是否获取到了页签数据
        current_tab_data = self.get_current_tab_data()
        if not current_tab_data:
            if self.tooltip:
                self.tooltip.show_tooltip("无法获取当前页签", status="error")
            return
        
        current_tab_title = current_tab_data['title']
        from utils.mqtt import global_mqtt_manager, MqttConnectionStatus
        
        # 获取当前页签的发布状态
        current_is_publishing = current_tab_data.get('is_publishing', False)
        new_is_publishing = not current_is_publishing
        
        if new_is_publishing:
            self._handle_start_publishing(current_tab_data, current_tab_title, global_mqtt_manager, MqttConnectionStatus)
        else:
            self._handle_stop_publishing(current_tab_data, current_tab_title, global_mqtt_manager)
    
    def _handle_start_publishing(self, current_tab_data, current_tab_title, global_mqtt_manager, MqttConnectionStatus):
        """处理开始发布逻辑"""
        # 切换为停止按钮
        self.publish_btn.update_icon("Stop.svg")
        
        # 检查MQTT连接状态
        mqtt_status = global_mqtt_manager.get_status(current_tab_title)
        if mqtt_status != MqttConnectionStatus.CONNECTED:
            # MQTT未连接，显示提示
            if self.tooltip:
                self.tooltip.show_tooltip("MQTT未连接，无法发布", status="error")
            # 恢复发布按钮状态
            self.publish_btn.update_icon("Release.svg")
            self._refresh_tooltips()
            return

        success = self._invoke_start_publishing(
            current_tab_data, current_tab_title, publish_mode=self.publish_mode
        )
        
        # 显示提示
        if self.tooltip:
            if success:
                self.tooltip.show_tooltip("开始发布", status="success")
                # 更新页签的发布状态
                current_tab_data['is_publishing'] = True
                self._refresh_tooltips()
            else:
                self.tooltip.show_tooltip("发布失败，请检查MQTT连接", status="error")
                self.publish_btn.update_icon("Release.svg")
                self._refresh_tooltips()
    
    def _handle_stop_publishing(self, current_tab_data, current_tab_title, global_mqtt_manager):
        """处理停止发布逻辑（非阻塞 QTimer 轮询）"""
        global_mqtt_manager.stop_publishing(current_tab_title)

        self._stop_wait_tab_data = current_tab_data
        self._stop_wait_tab_title = current_tab_title
        self._stop_wait_elapsed_ms = 0
        self.publish_btn.setEnabled(False)
        self._stop_publish_timer.start()

    def _is_publish_thread_destroyed(self, tab_title, global_mqtt_manager) -> bool:
        client = global_mqtt_manager.get_client(tab_title)
        if not client:
            return True
        pm = client.publish_manager
        if pm is None:
            return True
        return pm.is_thread_destroyed()

    def _finish_stop_publishing(self, timed_out: bool = False) -> None:
        from utils.logger import global_logger
        from utils.mqtt import global_mqtt_manager

        self._stop_publish_timer.stop()
        current_tab_data = self._stop_wait_tab_data
        current_tab_title = self._stop_wait_tab_title
        self._stop_wait_tab_data = None
        self._stop_wait_tab_title = None

        if timed_out:
            global_logger.warning(f"停止发布等待超时: {current_tab_title}")

        self.publish_btn.update_icon("Release.svg")
        self.publish_btn.setEnabled(True)

        if current_tab_data is not None:
            current_tab_data['is_publishing'] = False
        self._refresh_tooltips()

        if self.tooltip:
            status = "warning" if timed_out else "success"
            text = "停止发布（线程回收超时）" if timed_out else "停止发布"
            self.tooltip.show_tooltip(text, status=status)

    def _on_stop_publish_wait_tick(self) -> None:
        from utils.mqtt import global_mqtt_manager

        tab_title = self._stop_wait_tab_title
        if not tab_title:
            self._finish_stop_publishing()
            return

        self._stop_wait_elapsed_ms += self._stop_publish_timer.interval()
        if self._is_publish_thread_destroyed(tab_title, global_mqtt_manager):
            self._finish_stop_publishing()
            return
        if self._stop_wait_elapsed_ms >= 3000:
            self._finish_stop_publishing(timed_out=True)
    
    def on_mode_btn_clicked(self, mode):
        """发布模式按钮点击事件处理"""
        # 移除发布状态检查，允许在发布过程中切换模式
            
        # 保存当前整分钟状态，以便在模式切换时保持不变
        current_whole_minute = self.field_data.get('whole_minute', True)
        
        # 设置发布模式
        self.publish_mode = mode
        # 更新字段数据中的发布模式
        self.field_data['publish_mode'] = mode
        
        # 更新按钮状态
        if mode == "手动":
            self.loop_btn.setChecked(True)
            self.interval_btn.setChecked(False)
            self.publish_btn.setEnabled(True)
        else:
            self.loop_btn.setChecked(False)
            self.interval_btn.setChecked(True)
            self.publish_btn.setEnabled(False)
        self._refresh_tooltips()

        # 恢复之前的整分钟状态，确保切换模式时不影响其他配置
        self.field_data['whole_minute'] = current_whole_minute

        # 保存发布配置
        self.save_publish_config(self.field_data)
        
        # 通知父组件更新整分钟控件可见性
        self.parent.update_minute_visibility()
        self.parent.update_field_labels()

        current_tab_data = self.get_current_tab_data()
        if current_tab_data:
            from utils.mqtt import global_mqtt_manager
            if mode == "自动" or not self.get_publishing_status():
                global_mqtt_manager.set_publish_mode(current_tab_data['title'], mode)

        if mode == "自动":
            self._try_start_auto_publishing_when_connected()
        elif self.get_publishing_status():
            self._update_publishing_config()
    
    def _invoke_start_publishing(self, current_tab_data, current_tab_title, publish_mode=None):
        from utils.mqtt import global_mqtt_manager

        interval_seconds = int(self.field_data.get('interval', '60'))
        publish_interval = interval_seconds * 1000
        mode = publish_mode or self.publish_mode
        return global_mqtt_manager.start_publishing(
            tab_title=current_tab_title,
            publish_mode=mode,
            publish_interval=publish_interval,
            current_file=current_tab_data.get('current_file'),
            on_minute=self.field_data.get('whole_minute', False),
            publish_config=dict(self.field_data),
        )
    
    def _try_start_auto_publishing_when_connected(self) -> None:
        """切换到自动模式后：若 MQTT 已连接则立即按上报策略开始发布。"""
        if self.publish_mode != "自动":
            return

        current_tab_data = self.get_current_tab_data()
        if not current_tab_data:
            return

        current_tab_title = current_tab_data['title']
        from utils.mqtt import global_mqtt_manager, MqttConnectionStatus

        if global_mqtt_manager.get_status(current_tab_title) != MqttConnectionStatus.CONNECTED:
            return

        client = global_mqtt_manager.get_client(current_tab_title)
        pub_mgr = getattr(client, 'publish_manager', None) if client else None
        if pub_mgr and pub_mgr.is_publishing and pub_mgr.publish_mode == "自动":
            current_tab_data['is_publishing'] = True
            self.publish_btn.update_icon("Stop.svg")
            self._refresh_tooltips()
            return

        if current_tab_data.get('is_publishing', False) or (pub_mgr and pub_mgr.is_publishing):
            global_mqtt_manager.stop_publishing(current_tab_title)
            current_tab_data['is_publishing'] = False

        success = self._invoke_start_publishing(current_tab_data, current_tab_title, publish_mode="自动")

        current_tab_data['is_publishing'] = bool(success)
        if success:
            self.publish_btn.update_icon("Stop.svg")
        else:
            self.publish_btn.update_icon("Release.svg")
        self._refresh_tooltips()
    
    def _update_publishing_config(self):
        """更新正在发布的配置"""
        current_tab_data = self.get_current_tab_data()
        if not current_tab_data:
            return
        
        current_tab_title = current_tab_data['title']
        self._sync_runtime_publish_settings(current_tab_title)
    
    def set_field_data(self, field_data):
        """设置字段数据"""
        if field_data.get('publish_mode') not in ['手动', '自动']:
            field_data['publish_mode'] = "自动"  # 默认设置为自动模式
        
        super().set_field_data(field_data)
        
        # 更新按钮状态
        publish_mode = field_data.get('publish_mode', '自动')
        self.publish_mode = publish_mode
        if publish_mode == "手动":
            self.loop_btn.setChecked(True)
            self.interval_btn.setChecked(False)
            self.publish_btn.setEnabled(True)
        else:
            self.loop_btn.setChecked(False)
            self.interval_btn.setChecked(True)
            self.publish_btn.setEnabled(False)
        self._refresh_tooltips()

    def _on_publishing_status_changed(self, tab_title, is_publishing):
        """处理发布状态变化信号，更新UI状态"""
        # 更新对应的页签数据
        for tab_data in self.tab_manager.tab_pages:
            if tab_data['title'] == tab_title:
                tab_data['is_publishing'] = is_publishing
                break
        
        # 检查是否是当前活动页签
        current_tab_data = self.get_current_tab_data()
        if current_tab_data and current_tab_data['title'] == tab_title:
            # 更新发布按钮图标
            if is_publishing:
                self.publish_btn.update_icon("Stop.svg")
            else:
                self.publish_btn.update_icon("Release.svg")
            
            # 显示状态提示
            if self.tooltip:
                status_msg = "开始发布" if is_publishing else "停止发布"
                self.tooltip.show_tooltip(status_msg, status="success")
            
            # 发布模式按钮始终可用，确保发布过程中也可以修改配置
            self.loop_btn.setEnabled(True)
            self.interval_btn.setEnabled(True)
            
            # 根据当前模式决定发布按钮状态
            if self.publish_mode == "自动":
                self.publish_btn.setEnabled(False)
            else:
                self.publish_btn.setEnabled(True)
            self._refresh_tooltips()
    
    def _on_publish_config_changed(self, tab_title, config):
        """处理发布配置变化信号，更新前端显示"""
        # 检查是否是当前活动页签
        current_tab_data = self.get_current_tab_data()
        if current_tab_data and current_tab_data['title'] == tab_title:
            # 确保发布模式为手动或自动
            if config.get('publish_mode') not in ['手动', '自动']:
                config['publish_mode'] = "自动"  # 默认设置为自动模式
            
            # 保持整分钟状态不变，确保切换模式时不影响其他配置
            # 不再根据发布模式强制更改整分钟状态
            
            # 更新核心组件的字段数据
            self.set_field_data(config)
            
            # 通知父组件更新展示
            self.parent.display.set_field_data(config)
    
    def cleanup(self):
        try:
            global_logger.debug("开始清理发布控制核心资源")

            for btn_name in ('loop_btn', 'interval_btn', 'publish_btn'):
                btn = getattr(self, btn_name, None)
                if btn is None:
                    continue
                try:
                    btn.clicked.disconnect()
                except TypeError:
                    pass
            
            # 断开MQTT管理器信号连接
            try:
                from utils.mqtt import global_mqtt_manager
                global_mqtt_manager.publishing_status_changed.disconnect(self._on_publishing_status_changed)
                global_mqtt_manager.publish_config_changed.disconnect(self._on_publish_config_changed)
            except TypeError:
                pass
            except Exception:
                pass
            
            # 清理引用
            self.loop_btn = None
            self.interval_btn = None
            self.publish_btn = None
            
            super().cleanup()

            global_logger.debug("发布控制核心资源清理完成")
        except Exception as e:
            global_logger.error(f"清理发布控制核心资源失败: {e}")
