from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QButtonGroup, QLabel, QVBoxLayout, QWidget

from components.common.icon_button import IconButton as LineIconButton
from components.common.theme_preference_button import ThemePreferenceButton
from components.common.todo_popup import TodoPopup
from utils.sidebar_event_manager import SidebarEventManager
from utils.style_manager import global_style_manager
from utils.theme_manager import global_theme_manager
from utils.todo_store import pending_count


class Sidebar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.event_manager = SidebarEventManager(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(14)

        self._nav_button_group = QButtonGroup(self)
        self._nav_button_group.setExclusive(True)

        self.todo_icon = LineIconButton(LineIconButton.ICON_TODO, self)
        self.todo_icon.setFixedSize(48, 48)
        self.todo_icon.set_icon_size(18)
        self.todo_icon.set_line_width(1.6)
        self.todo_icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.todo_icon.setAutoDefault(False)
        self.todo_icon.setDefault(False)
        self.todo_icon.setToolTip("待办")
        self.todo_icon.clicked.connect(self._on_todo_clicked)
        layout.addWidget(self.todo_icon, 0, Qt.AlignmentFlag.AlignHCenter)
        self.refresh_todo_hint()

        layout.addStretch(1)

        self.bi_icon = LineIconButton(LineIconButton.ICON_BI, self)
        self.bi_icon.setFixedSize(48, 48)
        self.bi_icon.set_icon_size(17)
        self.bi_icon.set_line_width(1.6)
        self.bi_icon.setCheckable(True)
        self.bi_icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bi_icon.setAutoDefault(False)
        self.bi_icon.setDefault(False)
        self.bi_icon.setToolTip("BI")
        self.bi_icon.clicked.connect(self.event_manager.on_bi_icon_clicked)
        self._nav_button_group.addButton(self.bi_icon)
        layout.addWidget(self.bi_icon, 0, Qt.AlignmentFlag.AlignHCenter)

        self.mqtt_icon = LineIconButton(LineIconButton.ICON_ALM, self)
        self.mqtt_icon.setFixedSize(48, 48)
        self.mqtt_icon.set_icon_size(17)
        self.mqtt_icon.set_line_width(1.75)
        self.mqtt_icon.setCheckable(True)
        self.mqtt_icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mqtt_icon.setAutoDefault(False)
        self.mqtt_icon.setDefault(False)
        self.mqtt_icon.setToolTip("ALM")
        self.mqtt_icon.clicked.connect(self.event_manager.on_mqtt_icon_clicked)
        self._nav_button_group.addButton(self.mqtt_icon)
        layout.addWidget(self.mqtt_icon, 0, Qt.AlignmentFlag.AlignHCenter)

        self.http_icon = LineIconButton(LineIconButton.ICON_FS, self)
        self.http_icon.setFixedSize(48, 48)
        self.http_icon.set_icon_size(17)
        self.http_icon.set_line_width(1.6)
        self.http_icon.setCheckable(True)
        self.http_icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.http_icon.setAutoDefault(False)
        self.http_icon.setDefault(False)
        self.http_icon.setToolTip("FS")
        self.http_icon.clicked.connect(self.event_manager.on_http_icon_clicked)
        self._nav_button_group.addButton(self.http_icon)
        layout.addWidget(self.http_icon, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)

        self.theme_btn = ThemePreferenceButton(self)
        layout.addWidget(self.theme_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        self.download_icon = LineIconButton(LineIconButton.ICON_LOG, self)
        self.download_icon.setFixedSize(36, 36)
        self.download_icon.set_icon_size(13)
        self.download_icon.set_line_width(1.5)
        self.download_icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.download_icon.setAutoDefault(False)
        self.download_icon.setDefault(False)
        self.download_icon.setToolTip("HTTP request log")
        self.download_icon.clicked.connect(self.event_manager.on_log_icon_clicked)
        layout.addWidget(self.download_icon, 0, Qt.AlignmentFlag.AlignHCenter)

        self.version_label = QLabel("v1.0.0", self)
        self.version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.version_label, 0, Qt.AlignmentFlag.AlignHCenter)

        global_theme_manager.theme_changed.connect(self._on_theme_changed)
        self._apply_theme_styles()

        self.set_active_button("mqtt")

    def _on_todo_clicked(self) -> None:
        TodoPopup.toggle(self.todo_icon, on_pending_changed=self.refresh_todo_hint)

    def refresh_todo_hint(self, pending: int | None = None) -> None:
        count = pending_count() if pending is None else max(0, pending)
        self.todo_icon.setToolTip(f"待办 ({count})" if count else "待办")

    def _on_theme_changed(self, _theme: str) -> None:
        self._apply_theme_styles()
        self.refresh_todo_hint()

    def _apply_theme_styles(self) -> None:
        t = global_theme_manager.tokens
        self.setStyleSheet(global_style_manager.get_style("window", "sidebar"))
        self.download_icon.setStyleSheet(global_style_manager.get_style("button", "sidebar_log"))
        self.version_label.setStyleSheet(
            f"color: {t.sidebar_version_text}; font-size: 10px; background: transparent;"
        )
        self.theme_btn.refresh_theme()
        self.todo_icon.refresh_theme()
        nav_icon_style = global_style_manager.get_style("button", "sidebar_icon")
        for btn in (self.bi_icon, self.mqtt_icon, self.http_icon):
            btn.setStyleSheet(nav_icon_style)
            btn.update()
        self.download_icon.refresh_theme()
        self.download_icon.setStyleSheet(global_style_manager.get_style("button", "sidebar_log"))

    def set_mqtt_icon_clicked_callback(self, callback):
        self.event_manager.set_mqtt_icon_clicked_callback(callback)

    def set_bi_icon_clicked_callback(self, callback):
        self.event_manager.set_bi_icon_clicked_callback(callback)

    def set_http_icon_clicked_callback(self, callback):
        self.event_manager.set_http_icon_clicked_callback(callback)

    def set_log_icon_clicked_callback(self, callback):
        self.event_manager.set_log_icon_clicked_callback(callback)

    def set_active_button(self, button_type):
        mapping = {
            "mqtt": self.mqtt_icon,
            "bi": self.bi_icon,
            "http": self.http_icon,
        }
        target = mapping.get(str(button_type or "").strip())
        if target is None:
            return
        self._nav_button_group.blockSignals(True)
        for btn in mapping.values():
            btn.setChecked(btn is target)
        self._nav_button_group.blockSignals(False)
        for btn in mapping.values():
            btn.update()

    def cleanup(self):
        pass
