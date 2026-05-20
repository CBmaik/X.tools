from enum import Enum

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QWidget


class WindowState(Enum):
    NORMAL = 0
    DRAGGING = 1


class WindowBase(QWidget):
    def __init__(self):
        super().__init__()
        self.window_state = WindowState.NORMAL
        self.drag_start_pos = QPoint()
        self.window_start_pos = QPoint()
        self._drag_height = 36

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= self._drag_height:
            self.window_state = WindowState.DRAGGING
            self.drag_start_pos = event.globalPosition().toPoint()
            self.window_start_pos = self.pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.window_state == WindowState.DRAGGING:
            self.move(self.window_start_pos + event.globalPosition().toPoint() - self.drag_start_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.window_state = WindowState.NORMAL
        super().mouseReleaseEvent(event)

