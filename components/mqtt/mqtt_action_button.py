from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QColor
from components.custom_button import TextIconButton
from components.button_mini_spinner import MiniSpinnerWidget
from utils.style_manager import global_style_manager


class MqttActionButton(TextIconButton):
    """MQTT 配置页操作按钮：统一尺寸、主题样式、loading 动画"""

    _SPINNER_ACCENT = {
        'primary': QColor(255, 255, 255, 240),
        'danger': QColor(255, 200, 200, 240),
        'neutral': QColor(220, 220, 220, 220),
        'loading': QColor(13, 148, 136, 240),
    }

    def __init__(
        self,
        parent=None,
        text: str = '',
        icon_path: str = '',
        variant: str = 'primary',
    ):
        style_name = f'action_btn_{variant}'
        super().__init__(parent, text, icon_path, 'mqtt_page', style_name)
        self.setObjectName('MqttActionButton')
        self.setProperty('variant', variant)
        self._variant = variant
        self._is_loading = False
        self._saved_icon = QIcon()
        self._saved_text = text
        self._base_style = global_style_manager.get_style('mqtt_page', style_name)

        self.setFixedHeight(38)
        self.setMinimumWidth(108)
        self.setIconSize(QSize(18, 18))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        accent = self._SPINNER_ACCENT.get(variant, self._SPINNER_ACCENT['loading'])
        self._loading_spinner = MiniSpinnerWidget(self, size=16, accent=accent)
        self._loading_spinner.hide()

        if self._base_style:
            self.setStyleSheet(self._base_style)

    def apply_theme(self) -> None:
        """主题切换后刷新操作按钮样式与图标。"""
        style_name = f"action_btn_{self._variant}"
        self.style_name = style_name
        self._base_style = global_style_manager.get_style("mqtt_page", style_name)
        super().apply_theme()
        if self._is_loading:
            busy_style = global_style_manager.get_style(
                "mqtt_page", f"action_btn_{self._variant}_busy"
            )
            if not busy_style:
                busy_style = global_style_manager.get_style(
                    "mqtt_page", "action_btn_loading"
                )
            if busy_style:
                self.setStyleSheet(busy_style)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_loading_spinner()

    def _position_loading_spinner(self):
        x = 16
        y = (self.height() - self._loading_spinner.height()) // 2
        self._loading_spinner.move(x, max(0, y))
        self._loading_spinner.raise_()

    def _lazy_load_icon(self):
        if self._is_loading:
            return
        super()._lazy_load_icon()

    def set_loading(
        self,
        loading: bool,
        *,
        disable: bool = True,
        loading_text: str | None = None,
    ):
        if self._is_loading == loading:
            return
        self._is_loading = loading
        if loading:
            self._saved_text = self.text()
            self._saved_icon = self.icon()
            if loading_text:
                self.setText(loading_text)
            self.setIcon(QIcon())
            busy_style = global_style_manager.get_style(
                'mqtt_page', f'action_btn_{self._variant}_busy'
            )
            if not busy_style:
                busy_style = global_style_manager.get_style('mqtt_page', 'action_btn_loading')
            if busy_style:
                self.setStyleSheet(busy_style)
            self._loading_spinner.show()
            self._loading_spinner.start()
            if disable:
                self.setEnabled(False)
            self._position_loading_spinner()
            self._loading_spinner.raise_()
        else:
            self._loading_spinner.stop()
            self._loading_spinner.hide()
            self.setText(self._saved_text)
            if self._base_style:
                self.setStyleSheet(self._base_style)
            if self._saved_icon and not self._saved_icon.isNull():
                self.setIcon(self._saved_icon)
            elif self.icon_path:
                self._icon_loaded = False
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(0, self._lazy_load_icon)
            if disable:
                self.setEnabled(True)
