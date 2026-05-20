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
        self.label.setFont(QFont("Segoe UI", 11))
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet("color: rgba(255, 255, 255, 0.8); background: transparent;")
        inner_layout.addWidget(self.label, alignment=Qt.AlignmentFlag.AlignCenter)

        self.inner_container = inner_container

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
        painter.fillRect(self.rect(), QColor(34, 36, 39, 255))
        # 旋转弧在子控件上绘制；子控件 angle 变化时触发自身 update，此处仅铺底


class _SpinnerWidget(QWidget):
    """内部旋转动画组件"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)

    def start_animation(self):
        self._timer.start(30)

    def stop_animation(self):
        self._timer.stop()

    def _advance(self):
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        radius = min(w, h) / 2 - 4

        bg_color = QColor(60, 60, 60, 80)
        painter.setPen(QPen(bg_color, 3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(int(cx - radius), int(cy - radius), int(radius * 2), int(radius * 2))

        gradient = QConicalGradient(cx, cy, self._angle)
        gradient.setColorAt(0.0, QColor(0, 152, 255, 220))
        gradient.setColorAt(1.0, QColor(0, 152, 255, 30))
        painter.setPen(QPen(gradient, 3))
        painter.drawEllipse(int(cx - radius), int(cy - radius), int(radius * 2), int(radius * 2))
