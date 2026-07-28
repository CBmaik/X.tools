import json
import time
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget
from PyQt6.QtCore import Qt, QTimer
from components.custom_scroll_area import CustomScrollArea
from components.dialogs.dialog_chrome import DialogHeaderBar, apply_frameless_dialog_flags
from components.dialogs.rounded_dialog_shell import RoundedDialogShellMixin
from utils.style_manager import global_style_manager
from utils.theme_palette import surface_primary

class MqttMessagePopup(RoundedDialogShellMixin, QDialog):
    """
    MQTT消息弹窗组件
    用于显示MQTT订阅消息，10秒后自动关闭
    支持消息队列、非阻塞显示、滚动内容、动态大小
    """

    shell_fill_token = "background"
    
    # 静态消息队列管理
    message_queue = []
    max_queue_length = 10
    current_popup = None
    
    def __init__(self, parent=None, title="MQTT消息", content="", topic="", timestamp=None):
        super().__init__(parent)
        apply_frameless_dialog_flags(self)
        self.setModal(False)  # 非模态，不阻塞主界面
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)  # 置顶显示
        self.setMinimumSize(400, 200)  # 最小尺寸
        self.setMaximumSize(800, 600)  # 最大尺寸
        
        # 弹窗属性
        self.title = title
        self.content = content
        self.topic = topic
        self.timestamp = timestamp if timestamp else time.time()
        self.remaining_time = 10  # 剩余关闭时间（秒）
        
        # 拖动相关变量
        self.dragging = False
        self.drag_start_pos = None
        
        # 设置样式
        self.setStyleSheet(global_style_manager.get_style('mqtt_message_popup', 'dialog'))
        
        # 初始化UI
        self.init_ui()
        
        # 10秒后自动关闭
        self.auto_close_timer = QTimer(self)
        self.auto_close_timer.setInterval(1000)  # 每秒更新一次
        self.auto_close_timer.timeout.connect(self._on_timer_timeout)
        self.auto_close_timer.start()
    
    def init_ui(self):
        """
        初始化UI组件
        """
        # 创建主布局
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        self._chrome_header = DialogHeaderBar("MQTT订阅消息", self, parent=self)
        main_layout.addWidget(self._chrome_header)

        self._content_container = QWidget(self)
        self._content_container.setStyleSheet(f"background: {surface_primary()};")
        content_layout = QVBoxLayout(self._content_container)
        content_layout.setSpacing(15)
        content_layout.setContentsMargins(15, 15, 15, 15)
        
        # 创建标题区域容器
        title_container = QWidget(self._content_container)
        title_container.setStyleSheet(global_style_manager.get_style('mqtt_message_popup', 'title_bar'))
        title_layout = QVBoxLayout(title_container)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(8)

        # 标题和倒计时水平布局
        title_row_layout = QHBoxLayout()
        title_row_layout.setSpacing(10)
        title_row_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

        # 标题标签
        title_label = QLabel(self.title, title_container)
        title_label.setStyleSheet(global_style_manager.get_style('mqtt_message_popup', 'title'))
        title_label.setWordWrap(True)
        title_row_layout.addWidget(title_label, 1)

        # 关闭倒计时
        self.countdown_label = QLabel(f"{self.remaining_time}秒后自动关闭", title_container)
        self.countdown_label.setStyleSheet(global_style_manager.get_style('mqtt_message_popup', 'countdown'))
        title_row_layout.addWidget(self.countdown_label, 0, Qt.AlignmentFlag.AlignRight)

        title_layout.addLayout(title_row_layout)
        content_layout.addWidget(title_container)
        
        # 消息元信息区域
        meta_layout = QVBoxLayout()
        meta_layout.setSpacing(5)
        
        # 主题显示
        if self.topic:
            topic_label = QLabel(f"主题: {self.topic}", self)
            topic_label.setStyleSheet(global_style_manager.get_style('mqtt_message_popup', 'meta_info'))
            meta_layout.addWidget(topic_label)

        # 时间戳显示
        time_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.timestamp))
        time_label = QLabel(f"时间: {time_str}", self)
        time_label.setStyleSheet(global_style_manager.get_style('mqtt_message_popup', 'meta_info'))
        meta_layout.addWidget(time_label)
        
        content_layout.addLayout(meta_layout)
        
        # 创建内容滚动区域
        self._scroll_area = CustomScrollArea(self._content_container)
        self._scroll_area.setWidgetResizable(True)
        bg = surface_primary()
        self._scroll_area.setStyleSheet(f"""
            QScrollArea {{
                border: none;
                background: {bg};
            }}
            QScrollArea QWidget {{
                background: {bg};
            }}
        """)

        # 滚动区域内容
        scroll_content = QWidget()
        scroll_content.setStyleSheet(global_style_manager.get_style('mqtt_message_popup', 'content_area'))
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)

        # 内容标签
        content_label = QLabel(self.content, scroll_content)
        content_label.setStyleSheet(global_style_manager.get_style('mqtt_message_popup', 'message'))
        content_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        content_label.setWordWrap(True)
        content_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)  # 支持文本选择
        content_label.setMinimumHeight(100)

        scroll_layout.addWidget(content_label)
        self._scroll_area.setWidget(scroll_content)

        content_layout.addWidget(self._scroll_area, 1)  # 占据剩余空间
        
        # 创建按钮区域
        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # 创建关闭按钮
        close_btn = QPushButton("关闭", self._content_container)
        close_btn.setStyleSheet(global_style_manager.get_style('confirm_dialog', 'confirm_button'))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.close)
        button_layout.addWidget(close_btn)
        
        # 将按钮布局添加到内容布局
        content_layout.addLayout(button_layout)
        
        # 将内容容器添加到主布局
        main_layout.addWidget(self._content_container, 1)
        
        # 调整窗口大小以适应内容
        self.adjustSize()

    def apply_theme(self) -> None:
        sm = global_style_manager
        self.setStyleSheet(sm.get_style('mqtt_message_popup', 'dialog'))
        if hasattr(self, '_chrome_header'):
            self._chrome_header.apply_theme()
        if hasattr(self, '_content_container'):
            self._content_container.setStyleSheet(f"background: {surface_primary()};")
        if hasattr(self, '_scroll_area'):
            bg = surface_primary()
            self._scroll_area.setStyleSheet(f"""
                QScrollArea {{
                    border: none;
                    background: {bg};
                }}
                QScrollArea QWidget {{
                    background: {bg};
                }}
            """)
        for label in self.findChildren(QLabel):
            label.objectName()
            if label is getattr(self, 'countdown_label', None):
                label.setStyleSheet(sm.get_style('mqtt_message_popup', 'countdown'))
            elif '主题:' in label.text() or '时间:' in label.text():
                label.setStyleSheet(sm.get_style('mqtt_message_popup', 'meta_info'))
            elif label.text() == self.title:
                label.setStyleSheet(sm.get_style('mqtt_message_popup', 'title'))
            elif label.text() == self.content:
                label.setStyleSheet(sm.get_style('mqtt_message_popup', 'message'))
        for btn in self.findChildren(QPushButton):
            if btn.text() == "关闭":
                btn.setStyleSheet(sm.get_style('confirm_dialog', 'confirm_button'))
    
    def _on_timer_timeout(self):
        self.remaining_time -= 1
        self.countdown_label.setText(f"{self.remaining_time}秒后自动关闭")
        if self.remaining_time <= 0:
            self.close()

    def closeEvent(self, event):
        """
        定时器超时处理，更新倒计时
        """
        self.remaining_time -= 1
        self.countdown_label.setText(f"{self.remaining_time}秒后自动关闭")
        
        if self.remaining_time <= 0:
            self.close()
    
    def closeEvent(self, event):
        """
        关闭事件处理，清理资源
        """
        self.auto_close_timer.stop()
        MqttMessagePopup.current_popup = None
        
        # 检查是否有排队的消息
        if MqttMessagePopup.message_queue:
            # 显示下一条消息
            next_message = MqttMessagePopup.message_queue.pop(0)
            MqttMessagePopup._show_next_popup(**next_message)
        
        super().closeEvent(event)
    
    @staticmethod
    def _show_next_popup(parent=None, title="MQTT消息", content="", topic=""):
        """
        显示下一个弹窗
        """
        # 格式化JSON内容，使其更易读
        try:
            if isinstance(content, dict):
                formatted_content = json.dumps(content, ensure_ascii=False, indent=2)
            else:
                formatted_content = str(content)
        except Exception as e:
            formatted_content = f"JSON格式化失败: {str(e)}\n原始内容: {str(content)}"
        
        # 创建并显示弹窗
        popup = MqttMessagePopup(parent, title, formatted_content, topic)
        MqttMessagePopup.current_popup = popup
        popup.show()
    
    @staticmethod
    def show_popup(parent=None, title="MQTT消息", content="", topic=""):
        """
        静态方法，显示MQTT消息弹窗
        支持消息队列，非阻塞显示
        
        参数:
            parent: 父窗口
            title: 弹窗标题（key+val）
            content: 弹窗内容（完整JSON消息）
            topic: 消息主题
        """
        # 如果当前已有弹窗显示，将消息加入队列
        if MqttMessagePopup.current_popup:
            # 检查队列长度，避免无限增长
            if len(MqttMessagePopup.message_queue) < MqttMessagePopup.max_queue_length:
                MqttMessagePopup.message_queue.append({
                    'parent': parent,
                    'title': title,
                    'content': content,
                    'topic': topic
                })
        else:
            # 直接显示弹窗
            MqttMessagePopup._show_next_popup(parent, title, content, topic)
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            # 停止自动关闭定时器
            if hasattr(self, 'auto_close_timer'):
                self.auto_close_timer.stop()
                # 断开信号连接
                try:
                    self.auto_close_timer.timeout.disconnect()
                except TypeError:
                    pass
            
            # 清理静态引用
            MqttMessagePopup.current_popup = None
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"清理MQTT消息弹窗资源失败: {e}")
