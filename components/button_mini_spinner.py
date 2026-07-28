from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPainter, QColor, QPen, QConicalGradient


class MiniSpinnerWidget(QWidget):
    """按钮内嵌旋转 loading 指示器"""

    def __init__(self, parent=None, size: int = 16, accent: QColor = None):
        super().__init__(parent)
        self._size = size
        self._accent = accent or QColor(13, 148, 136, 230)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_accent(self, color: QColor):
        self._accent = color or QColor(13, 148, 136, 230)
        self.update()

    def start(self):
        if not self._timer.isActive():
            self._timer.start(30)

    def stop(self):
        self._timer.stop()

    def _advance(self):
        self._angle = (self._angle + 8) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        radius = min(w, h) / 2 - 2

        track = QColor(self._accent)
        track.setAlpha(50)
        painter.setPen(QPen(track, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(int(cx - radius), int(cy - radius), int(radius * 2), int(radius * 2))

        gradient = QConicalGradient(cx, cy, self._angle)
        gradient.setColorAt(0.0, self._accent)
        dim = QColor(self._accent)
        dim.setAlpha(40)
        gradient.setColorAt(1.0, dim)
        painter.setPen(QPen(gradient, 2))
        painter.drawEllipse(int(cx - radius), int(cy - radius), int(radius * 2), int(radius * 2))
