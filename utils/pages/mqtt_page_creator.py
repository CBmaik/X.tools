from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt
from components.mqtt import MqttConfigForm
from utils.qt_scale import scaled
from utils.style_manager import global_style_manager

class MqttPageCreator:
    """MQTT页面创建器"""
    
    @staticmethod
    def create_mqtt_page(parent, title, config, tooltip=None):
        """创建MQTT页面"""
        # 创建MQTT页面
        mqtt_page = QWidget(parent)
        mqtt_page.setStyleSheet(global_style_manager.get_style('mqtt_page', 'page'))
        
        # 为MQTT页面添加垂直布局，替代原来的 horizontal 布局
        mqtt_page_layout = QVBoxLayout(mqtt_page)
        mqtt_page_layout.setSpacing(0)
        mqtt_page_layout.setContentsMargins(0, 0, 0, 0)
        
        # ------------------ 主内容区域 ------------------
        main_content_container = QWidget(mqtt_page)
        main_content_container.setObjectName("MqttMainContent")
        main_content_container.setStyleSheet(global_style_manager.get_style('mqtt_page', 'right_content_container'))
        main_content_layout = QVBoxLayout(main_content_container)
        main_content_layout.setSpacing(scaled(16, mqtt_page, minimum=12))
        side_pad = scaled(150, mqtt_page, minimum=48)
        main_content_layout.setContentsMargins(
            side_pad,
            scaled(12, mqtt_page, minimum=8),
            side_pad,
            scaled(20, mqtt_page, minimum=12),
        )
        
        # 添加MQTT配置标题
        mqtt_config_label = QLabel("MQTT配置", main_content_container)
        mqtt_config_label.setObjectName("MqttConfigTitle")
        mqtt_config_label.setStyleSheet(global_style_manager.get_style('mqtt_page', 'config_label'))
        mqtt_config_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_content_layout.addWidget(mqtt_config_label, 0, Qt.AlignmentFlag.AlignTop)
        
        # 创建MQTT配置表单组件
        mqtt_form = MqttConfigForm(main_content_container, title=title, config=config, tooltip=tooltip)
        
        # 添加表单到主布局
        main_content_layout.addWidget(mqtt_form, 1)
        
        # 将主内容区域添加到页面布局
        mqtt_page_layout.addWidget(main_content_container, 1)

        # 返回创建的页面、表单和关键控件引用（避免后续 findChild 查找）
        return mqtt_page, mqtt_form, main_content_container, mqtt_config_label