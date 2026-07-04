"""应用页顶栏：拖动移动窗口；全屏下单击不还原，最大化时拖动才还原。"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QWidget


class AppPageHeader(QWidget):
    HEADER_HEIGHT = 38

    def __init__(self, parent: QWidget | None = None, *, main_window: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AppPageHeader")
        self.setFixedHeight(self.HEADER_HEIGHT)
        self._main_window = main_window
        self._dragging = False
        self._drag_press_global = QPoint()
        self._drag_window_pos = QPoint()
        self._pending_restore_global: QPoint | None = None

    def _host_window(self) -> QWidget | None:
        if self._main_window is not None:
            return self._main_window
        win = self.window()
        return win if win is not self else None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)

        host = self._host_window()
        if host is None:
            return super().mousePressEvent(event)

        # 全屏时顶栏单击/拖动均不退出全屏或缩小窗口（仍可用窗口控制钮或双击退出）
        if host.isFullScreen():
            event.accept()
            return

        global_pos = event.globalPosition().toPoint()
        self._dragging = True
        self._drag_press_global = global_pos
        self._drag_window_pos = host.pos()
        if hasattr(host, "is_chrome_maximized") and host.is_chrome_maximized():
            self._pending_restore_global = global_pos
        else:
            self._pending_restore_global = None
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self._dragging:
            return super().mouseMoveEvent(event)

        host = self._host_window()
        if host is None:
            return super().mouseMoveEvent(event)

        global_pos = event.globalPosition().toPoint()
        if self._pending_restore_global is not None:
            moved = (global_pos - self._pending_restore_global).manhattanLength()
            if moved >= QApplication.startDragDistance() and hasattr(host, "_restore_before_title_drag"):
                host._restore_before_title_drag(self._pending_restore_global)
                self._pending_restore_global = None
                self._drag_window_pos = host.pos()

        host.move(self._drag_window_pos + global_pos - self._drag_press_global)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._pending_restore_global = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            host = self._host_window()
            if host is not None and hasattr(host, "toggle_chrome_maximize"):
                host.toggle_chrome_maximize()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)
