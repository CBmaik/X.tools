from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from components.common.icon_button import IconButton as LineIconButton
from utils.sidebar_animation_manager import SidebarAnimationManager
from utils.sidebar_event_manager import SidebarEventManager
from utils.style_manager import global_style_manager


class Sidebar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(70)
        self.setStyleSheet(global_style_manager.get_style("window", "sidebar"))
        self.event_manager = SidebarEventManager(self)
        self.animation_manager = SidebarAnimationManager(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(14)

        self.menu_btn = QPushButton("☰", self)
        self.menu_btn.setFixedSize(34, 30)
        self.menu_btn.setStyleSheet(global_style_manager.get_style("button", "settings"))
        self.menu_btn.clicked.connect(self.animation_manager.toggle_sidebar)
        layout.addWidget(self.menu_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)

        self.mqtt_icon = LineIconButton(LineIconButton.ICON_ALM, self)
        self.mqtt_icon.setFixedSize(54, 54)
        self.mqtt_icon.set_icon_size(18)
        self.mqtt_icon.set_line_width(2.2)
        self.mqtt_icon.setCheckable(True)
        self.mqtt_icon.setToolTip("ALM")
        self.mqtt_icon.clicked.connect(self.event_manager.on_mqtt_icon_clicked)
        layout.addWidget(self.mqtt_icon, 0, Qt.AlignmentFlag.AlignHCenter)

        self.http_icon = LineIconButton(LineIconButton.ICON_HTTP, self)
        self.http_icon.setFixedSize(54, 54)
        self.http_icon.set_icon_size(18)
        self.http_icon.set_line_width(2.0)
        self.http_icon.setCheckable(True)
        self.http_icon.setToolTip("HTTP")
        self.http_icon.clicked.connect(self.event_manager.on_http_icon_clicked)
        layout.addWidget(self.http_icon, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)

        self.download_icon = LineIconButton(LineIconButton.ICON_LOG, self)
        self.download_icon.setFixedSize(36, 36)
        self.download_icon.set_icon_size(13)
        self.download_icon.set_line_width(2.0)
        self.download_icon.setStyleSheet("""
            QPushButton {
                background: #2e3033;
                border: none;
                border-radius: 18px;
            }
            QPushButton:hover {
                background: #3e4043;
            }
            QPushButton:pressed {
                background: #4a4d50;
            }
        """)
        self.download_icon.setToolTip("HTTP request log")
        self.download_icon.clicked.connect(self.event_manager.on_log_icon_clicked)
        layout.addWidget(self.download_icon, 0, Qt.AlignmentFlag.AlignHCenter)

        self.version_label = QLabel("v1.0.0", self)
        self.version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.version_label.setStyleSheet("color: #c7c7c7; font-size: 10px; background: transparent;")
        layout.addWidget(self.version_label, 0, Qt.AlignmentFlag.AlignHCenter)

        self.set_active_button("mqtt")

    def set_mqtt_icon_clicked_callback(self, callback):
        self.event_manager.set_mqtt_icon_clicked_callback(callback)

    def set_http_icon_clicked_callback(self, callback):
        self.event_manager.set_http_icon_clicked_callback(callback)

    def set_log_icon_clicked_callback(self, callback):
        self.event_manager.set_log_icon_clicked_callback(callback)

    def set_active_button(self, button_type):
        self.mqtt_icon.setChecked(button_type == "mqtt")
        self.http_icon.setChecked(button_type == "http")

    def cleanup(self):
        pass
