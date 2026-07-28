from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QConicalGradient


class TableLoadingOverlay(QWidget):
    """表格加载遮罩层组件 - 绝对定位覆盖整个父容器，内容居中"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_widget = parent

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

        inner_container = QWidget(self)
        inner_container.setStyleSheet("background: transparent;")

        inner_layout = QVBoxLayout(inner_container)
        inner_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        inner_layout.setSpacing(12)

        self.spinner = _SpinnerWidget(inner_container)
        self.spinner.setFixedSize(40, 40)
        inner_layout.addWidget(self.spinner, alignment=Qt.AlignmentFlag.AlignCenter)

        self.label = QLabel("正在加载测点数据...")
        self.label.setObjectName("TableLoadingLabel")
        self.label.setFont(QFont("Segoe UI", 11))
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from utils.theme_styles import apply_themed_style

        apply_themed_style(self.label, "loading_overlay_label")
        inner_layout.addWidget(self.label, alignment=Qt.AlignmentFlag.AlignCenter)

        self.inner_container = inner_container
        self.apply_theme()

    def set_message(self, text: str) -> None:
        """更新遮罩提示文案（测点/事件/服务）。"""
        self.label.setText(str(text or "").strip() or "正在加载数据...")

    @staticmethod
    def message_for_tab_index(tab_index: int) -> str:
        if tab_index == 1:
            return "正在加载事件数据..."
        if tab_index == 2:
            return "正在加载服务数据..."
        return "正在加载测点数据..."

    def apply_theme(self) -> None:
        from utils.theme_styles import _apply_style_to_widget

        _apply_style_to_widget(self.label)
        if hasattr(self, "spinner") and hasattr(self.spinner, "apply_theme"):
            self.spinner.apply_theme()
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._resize_to_parent()
        self.raise_()
        self.update()
        # 仅由子 _SpinnerWidget 的定时器驱动动画，避免双 30ms 定时器重复 update 主遮罩
        self.spinner.start_animation()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.spinner.stop_animation()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_to_parent()

    def _resize_to_parent(self):
        if self.parent_widget:
            geo = self.parent_widget.geometry()
            if geo.width() > 0 and geo.height() > 0:
                self.setGeometry(0, 0, geo.width(), geo.height())
                cw = self.width()
                ch = self.height()
                iw = max(160, self.inner_container.sizeHint().width())
                ih = max(80, self.inner_container.sizeHint().height())
                ix = (cw - iw) / 2
                iy = (ch - ih) / 2
                self.inner_container.setGeometry(int(ix), int(iy), int(iw), int(ih))

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)


class _SpinnerWidget(QWidget):
    """内部旋转动画组件"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)

    def apply_theme(self) -> None:
        self.update()

    def start_animation(self):
        self._timer.start(30)

    def stop_animation(self):
        self._timer.stop()

    def _advance(self):
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, event):
        from utils.theme_palette import is_app_dark

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        radius = min(w, h) / 2 - 4

        if is_app_dark():
            bg_color = QColor(60, 60, 60, 80)
        else:
            bg_color = QColor(0, 0, 0, 28)
        painter.setPen(QPen(bg_color, 3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(int(cx - radius), int(cy - radius), int(radius * 2), int(radius * 2))

        gradient = QConicalGradient(cx, cy, self._angle)
        gradient.setColorAt(0.0, QColor(0, 152, 255, 220))
        gradient.setColorAt(1.0, QColor(0, 152, 255, 30))
        painter.setPen(QPen(gradient, 3))
        painter.drawEllipse(int(cx - radius), int(cy - radius), int(radius * 2), int(radius * 2))
