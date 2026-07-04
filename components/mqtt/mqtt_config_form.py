from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QFrame, QPushButton
from PyQt6.QtCore import Qt
import os
import time
from components.form_widget import FormWidget
from components.mqtt.mqtt_action_button import MqttActionButton
from components.toggle_switch import ToggleSwitch
from utils.style_manager import global_style_manager
from utils.config_manager import global_config_manager
from utils.mqtt import global_mqtt_manager, MqttConnectionStatus
from utils.mqtt.mqtt_config_manager import global_mqtt_config_manager
from utils.mqtt.mqtt_config_validator import MqttConfigValidator
from utils.mqtt.subscribe_write_map_utils import normalize_subscribe_write_map_rows
from utils.logger import global_logger


class MqttConfigForm(QWidget):
    """MQTT配置表单组件"""

    _TOOLTIP_DATA_STORAGE = (
        "数据储存\n"
        "• 开启后，本页签 MQTT 发布的数据会写入本地数据库并供实时查看\n"
        "• 关闭后，发布消息不再入库，前端也不会收到对应实时更新\n"
        "• 容量为单库大小上限（50M～1G），超限将自动清理至约 60%\n"
        "• 需在未连接状态下修改，保存/连接后按页签配置生效"
    )

    def __init__(self, parent=None, title=None, config=None, tooltip=None):
        super().__init__(parent)
        self.parent = parent
        self.title = title
        self.config = config if config else {}
        self.app_tooltip = tooltip
        
        self.subscribe_config_cache = {
            'subscribe_tip_enabled': self.config.get('subscribe_tip_enabled', False),
            'subscribe_tip_type': self.config.get('subscribe_tip_type', 'tooltip'),
            'subscribe_topic_config': self.config.get('subscribe_topic_config', []),
            'subscribe_write_map_rows': normalize_subscribe_write_map_rows(self.config),
        }
        
        self.init_form()
    
    def _get_tooltip_for_connect(self):
        """解析用于 MQTT 连接的 Tooltip（优先构造时注入，否则 app_tooltip 统一解析）。"""
        if self.app_tooltip is not None:
            return self.app_tooltip
        from utils.app_tooltip import resolve_tooltip
        return resolve_tooltip(self)
    
    def init_form(self):
        """初始化表单"""
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(16)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        self.form_widget = FormWidget(self)
        self.form_widget.configure_mqtt_layout()
        scroll_area = self.form_widget.create_scroll_area(
            style_category='mqtt_page',
            style_name='scroll_area',
        )
        self.add_form_fields()
        
        self.connect_btn = MqttActionButton(
            self,
            text="连接",
            icon_path="creatives/Connect.svg",
            variant="primary",
        )
        self.connect_btn.clicked.connect(self.on_connect_btn_clicked)
        
        self.disconnect_btn = MqttActionButton(
            self,
            text="断开连接",
            icon_path="creatives/Disconnect.svg",
            variant="danger",
        )
        self.disconnect_btn.clicked.connect(self.on_disconnect_btn_clicked)
        
        self.connecting_btn = MqttActionButton(
            self,
            text="连接中",
            icon_path="",
            variant="loading",
        )
        self.connecting_btn.setCursor(Qt.CursorShape.ArrowCursor)
        
        self.cancel_btn = MqttActionButton(
            self,
            text="取消",
            icon_path="creatives/Stop.svg",
            variant="neutral",
        )
        self.cancel_btn.clicked.connect(self.on_cancel_btn_clicked)
        
        self.update_button_visibility()
        
        try:
            if global_mqtt_manager:
                global_mqtt_manager.connection_status_changed.connect(self.on_mqtt_status_changed)
        except RuntimeError as e:
            global_logger.warning(f"连接MQTT管理器信号失败: {e}")
        
        action_separator = QFrame(self)
        action_separator.setObjectName('MqttActionSeparator')
        action_separator.setFrameShape(QFrame.Shape.NoFrame)
        action_separator.setStyleSheet(global_style_manager.get_style('mqtt_page', 'action_separator'))
        action_separator.setFixedHeight(1)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        btn_layout.setContentsMargins(0, 12, 0, 0)
        btn_layout.addStretch(1)
        btn_layout.addWidget(self.connect_btn)
        btn_layout.addWidget(self.connecting_btn)
        btn_layout.addWidget(self.cancel_btn)
        btn_layout.addWidget(self.disconnect_btn)
        
        main_layout.addWidget(scroll_area, 1)
        main_layout.addWidget(action_separator)
        main_layout.addLayout(btn_layout)
    
    def add_form_fields(self):
        """添加表单字段（五区分区）"""
        fw = self.form_widget
        
        service_layout = fw.begin_section('服务配置')
        fw.add_field('name', 'line_edit', '名称：', layout=service_layout,
                     initial_value=self.title, required=True)
        fw.add_field('server', 'line_edit', '服务器地址：', layout=service_layout,
                     initial_value=self.config.get('server', ''), required=True)
        fw.add_field('port', 'line_edit', '端口：', layout=service_layout,
                     initial_value=str(self.config.get('port', '')), required=True, max_width=120)
        fw.add_field('username', 'line_edit', '用户名：', layout=service_layout,
                     initial_value=self.config.get('username', ''))
        fw.add_field('password', 'line_edit', '密码：', layout=service_layout,
                     initial_value=self.config.get('password', ''),
                     password=False, required=True)
        fw.add_field('client_id', 'line_edit', '客户端ID：', layout=service_layout,
                     initial_value=self.config.get('client_id', f'mqtt_publisher_{int(time.time())}'))
        fw.end_section()
        
        publish_layout = fw.begin_section('发布配置')
        fw.add_field('topic', 'line_edit', '主题：', layout=publish_layout,
                     initial_value=self.config.get('topic', ''), required=True)
        fw.end_section()
        
        subscribe_layout = fw.begin_section('订阅配置')
        fw.add_field(
            'sub_topics',
            'text_edit',
            '订阅主题：',
            layout=subscribe_layout,
            initial_value=self.config.get('sub_topics', ''),
            placeholder='每行一个主题，例如：test/topic1\ntest/topic2',
            min_height=72,
        )
        fw.end_section()
        
        other_layout = fw.begin_section('其他设置')
        data_storage_label = fw.create_label('数据储存：', use_mqtt_style=True)
        data_storage_label_row = QWidget(fw._scroll_content or self)
        data_storage_label_layout = QHBoxLayout(data_storage_label_row)
        data_storage_label_layout.setContentsMargins(0, 0, 0, 0)
        data_storage_label_layout.setSpacing(6)
        data_storage_label_layout.addWidget(data_storage_label, 0)
        data_storage_label_layout.addWidget(
            self._create_hint_icon(self._TOOLTIP_DATA_STORAGE),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        data_storage_label_layout.addStretch(1)

        data_storage_row = QHBoxLayout()
        data_storage_row.setSpacing(10)
        data_storage_row.setAlignment(Qt.AlignmentFlag.AlignLeft)
        
        self.data_storage_switch = ToggleSwitch(fw._scroll_content or self)
        self.data_storage_switch.setFixedSize(40, 20)
        self.data_storage_switch.state_changed.connect(self._on_data_storage_switch_changed)
        self.data_storage_switch.is_on = self.config.get('data_storage_enabled', True)
        data_storage_row.addWidget(self.data_storage_switch)
        
        self.data_retention_combo = fw.create_combo_box(
            options={'50': '50M', '100': '100M', '200': '200M', '500': '500M', '1024': '1G'},
            initial_value=str(self.config.get('data_retention_size', '50'))
        )
        fw.fields['data_retention_size'] = self.data_retention_combo
        fw.field_types['data_retention_size'] = 'combo_box'
        self.data_retention_combo.currentTextChanged.connect(
            lambda text: fw._on_value_changed('data_retention_size', text)
        )
        data_storage_row.addWidget(self.data_retention_combo)
        data_storage_row.addStretch(1)
        other_layout.addRow(data_storage_label_row, data_storage_row)
        
        point_batch_label_row = QWidget(fw._scroll_content or self)
        point_batch_label_layout = QHBoxLayout(point_batch_label_row)
        point_batch_label_layout.setContentsMargins(0, 0, 0, 0)
        point_batch_label_layout.setSpacing(0)
        point_batch_label = fw.create_label('组包测点：', use_mqtt_style=True)
        point_batch_label_layout.addWidget(point_batch_label, 0)
        point_batch_label_layout.addStretch(1)
        
        point_batch_row = QHBoxLayout()
        point_batch_row.setSpacing(10)
        point_batch_row.setAlignment(Qt.AlignmentFlag.AlignLeft)
        
        point_batch_line_edit = fw.create_line_edit(
            initial_value=str(self.config.get('point_batch_size', 50))
        )
        point_batch_line_edit.setMaximumWidth(100)
        fw.fields['point_batch_size'] = point_batch_line_edit
        fw.field_types['point_batch_size'] = 'line_edit'
        point_batch_line_edit.textChanged.connect(
            lambda text: fw._on_value_changed('point_batch_size', text)
        )
        
        point_batch_unit = fw.create_label('个', use_mqtt_style=True)
        
        point_batch_row.addWidget(point_batch_line_edit, 0)
        point_batch_row.addWidget(point_batch_unit, 0)
        point_batch_row.addStretch(1)
        
        other_layout.addRow(point_batch_label_row, point_batch_row)
        
        fw.end_section()
        
        self._update_data_storage_visibility(self.data_storage_switch.is_on)
    
    def validate_form(self):
        """验证表单"""
        form_data = self.get_form_data()
        is_valid, missing_fields, error_msg = MqttConfigValidator.validate_config(form_data)
        return is_valid, missing_fields
    
    def get_form_data(self):
        """获取表单数据"""
        form_data = self.form_widget.get_all_values()
        form_data.update(self.subscribe_config_cache)
        form_data['data_storage_enabled'] = self.data_storage_switch.is_on
        return form_data
    
    def update_button_visibility(self):
        """根据MQTT连接状态更新按钮可见性"""
        mqtt_status = global_mqtt_manager.get_status(self.title)
        is_connecting = mqtt_status in [
            MqttConnectionStatus.CONNECTING,
            MqttConnectionStatus.RECONNECTING,
        ]
        self.connect_btn.setVisible(mqtt_status == MqttConnectionStatus.DISCONNECTED)
        self.connect_btn.set_loading(False)
        self.connecting_btn.setVisible(is_connecting)
        self.connecting_btn.set_loading(is_connecting, disable=False)
        self.cancel_btn.setVisible(is_connecting)
        self.disconnect_btn.setVisible(mqtt_status == MqttConnectionStatus.CONNECTED)
        self.update_form_editable()
    
    def update_form_editable(self):
        """根据MQTT连接状态更新表单字段的可编辑状态"""
        mqtt_status = global_mqtt_manager.get_status(self.title)
        is_editable = mqtt_status == MqttConnectionStatus.DISCONNECTED
        for field_name, field in self.form_widget.fields.items():
            field.setEnabled(is_editable)
        self.data_storage_switch.setEnabled(is_editable)
    
    def on_mqtt_status_changed(self, tab_title, status):
        """处理MQTT连接状态变化"""
        if tab_title == self.title:
            self.update_button_visibility()
    
    def on_cancel_btn_clicked(self):
        """取消按钮点击事件"""
        global_mqtt_manager.disconnect_tab(self.title)
    
    def on_connect_btn_clicked(self):
        """连接按钮点击事件"""
        self.connect_btn.set_loading(True)
        try:
            form_data = self.get_form_data()
            new_title = form_data['name'].strip() if form_data['name'].strip() else self.title
            if new_title != self.title:
                old_config_path = global_config_manager.get_config_path(self.title)
                new_config_path = global_config_manager.get_config_path(new_title)
                if os.path.exists(old_config_path) and not os.path.exists(new_config_path):
                    os.rename(old_config_path, new_config_path)
                    global_logger.info(f'配置文件已重命名: {old_config_path} -> {new_config_path}')
            client_config = global_mqtt_config_manager.build_client_config(form_data, self.config)
            tooltip = self._get_tooltip_for_connect()
            success, error_msg = global_mqtt_config_manager.update_config(
                new_title, client_config, global_mqtt_manager, tooltip
            )
            if not success:
                global_logger.warning(f'MQTT配置验证失败：{error_msg}')
                tt = self._get_tooltip_for_connect()
                if tt:
                    try:
                        tt.show_tooltip(error_msg, status='error')
                    except Exception:
                        pass
                return
            self.config = global_mqtt_config_manager.load_config(new_title)
            if new_title != self.title:
                self.title = new_title
        finally:
            self.connect_btn.set_loading(False)
    
    def on_disconnect_btn_clicked(self):
        """断开连接按钮点击事件"""
        global_mqtt_manager.disconnect_tab(self.title)
    
    def _create_hint_icon(self, tooltip: str) -> QPushButton:
        btn = QPushButton("?", self)
        btn.setObjectName("MqttDataStorageHintIcon")
        btn.setFlat(True)
        btn.setFixedSize(14, 14)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(tooltip)
        btn.setStyleSheet(
            "QPushButton#MqttDataStorageHintIcon {"
            "  background: transparent;"
            "  color: rgba(245, 197, 24, 0.92);"
            "  border: 1px solid rgba(245, 197, 24, 0.5);"
            "  border-radius: 7px;"
            "  font-size: 9px;"
            "  font-weight: 600;"
            "  padding: 0;"
            "  min-width: 14px; max-width: 14px;"
            "  min-height: 14px; max-height: 14px;"
            "}"
            "QPushButton#MqttDataStorageHintIcon:hover {"
            "  background: rgba(245, 197, 24, 0.14);"
            "  color: rgba(255, 214, 102, 1);"
            "  border-color: rgba(245, 197, 24, 0.75);"
            "}"
        )
        return btn

    def _on_data_storage_switch_changed(self, is_on):
        """数据储存开关状态变化事件"""
        self._update_data_storage_visibility(is_on)
    
    def _update_data_storage_visibility(self, is_visible):
        """更新数据储存下拉框的可见性"""
        self.data_retention_combo.setVisible(is_visible)
        if not is_visible:
            self.data_retention_combo.setCurrentText('0')
        else:
            if self.data_retention_combo.currentText() == '0':
                self.data_retention_combo.setCurrentText('50')
    
    def get_save_button(self):
        """获取保存按钮（为保持兼容性，返回连接按钮）"""
        return self.connect_btn
    
    def get_field_names_map(self):
        """获取字段名映射，用于错误提示时显示友好的字段名称"""
        return {
            'name': '名称',
            'server': '服务器地址',
            'port': '端口',
            'password': '密码',
            'topic': '主题'
        }
    
    def apply_theme(self) -> None:
        """主题切换后刷新 MQTT 配置表单样式。"""
        self.form_widget.apply_theme()
        for attr in ("connect_btn", "disconnect_btn", "connecting_btn", "cancel_btn"):
            btn = getattr(self, attr, None)
            if btn is not None:
                btn.apply_theme()

    def cleanup(self):
        try:
            try:
                self.data_storage_switch.state_changed.disconnect(
                    self._on_data_storage_switch_changed
                )
            except (TypeError, AttributeError):
                pass
            for attr, handler in (
                ("connect_btn", self.on_connect_btn_clicked),
                ("disconnect_btn", self.on_disconnect_btn_clicked),
                ("cancel_btn", self.on_cancel_btn_clicked),
            ):
                btn = getattr(self, attr, None)
                if btn is None:
                    continue
                try:
                    btn.clicked.disconnect(handler)
                except TypeError:
                    pass
            try:
                global_mqtt_manager.connection_status_changed.disconnect(
                    self.on_mqtt_status_changed
                )
            except TypeError:
                pass
            try:
                self.form_widget.cleanup()
            except Exception as form_e:
                global_logger.error(f"清理表单组件失败: {form_e}")
            self.config = None
            self.parent = None
        except Exception as e:
            global_logger.error(f"清理MQTT配置表单资源失败: {e}")
