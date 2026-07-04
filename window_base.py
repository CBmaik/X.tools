from __future__ import annotations

from enum import Enum

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QBitmap,
    QImage,
    QMouseEvent,
    QPainter,
)
from PyQt6.QtWidgets import QApplication, QWidget

WINDOW_CORNER_RADIUS = 10
_WINDOW_MASK_SUPERSAMPLE = 4


def _build_antialiased_round_bitmap(width: int, height: int, radius: float) -> QBitmap:
    """超采样绘制圆角矩形再缩小，避免 setMask 多边形锯齿。"""
    scale = _WINDOW_MASK_SUPERSAMPLE
    sw = max(1, width * scale)
    sh = max(1, height * scale)
    scaled_radius = radius * scale
    image = QImage(sw, sh, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(Qt.GlobalColor.white)
    painter.drawRoundedRect(
        QRectF(0.5, 0.5, float(sw) - 1.0, float(sh) - 1.0),
        scaled_radius,
        scaled_radius,
    )
    painter.end()
    if scale > 1:
        image = image.scaled(
            width,
            height,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    return QBitmap.fromImage(image.createAlphaMask())


class WindowState(Enum):
    NORMAL = 0
    DRAGGING = 1
    RESIZING = 2


class WindowBase(QWidget):
    """无边框主窗口基类：标题栏拖拽 + 八向边缘缩放 + 可靠的最大化/还原（手动记录几何）。"""

    _GEOMETRY_TOLERANCE = 6

    def __init__(self) -> None:
        super().__init__()
        self.window_state = WindowState.NORMAL
        self.drag_start_pos = QPoint()
        self.window_start_pos = QPoint()
        self._drag_height = 36
        self._resize_margin = 6
        self._resize_edges = Qt.Edge(0)
        self._resize_start_global = QPoint()
        self._resize_start_geometry = QRect()
        self._resize_cursor_edges = Qt.Edge(0)
        self._resize_filter_installed = False
        self._chrome_maximized = False
        self._chrome_normal_geometry: QRect | None = None
        self._chrome_ui_sync_scheduled = False
        self._title_drag_restore_global: QPoint | None = None
        self._window_corner_radius = 0
        self.setMouseTracking(True)
        QTimer.singleShot(0, self._ensure_resize_event_filter)

    def _sync_window_round_mask(self) -> None:
        """无边框窗口用 QSS border-radius 不会裁剪 HWND；需抗锯齿位图 mask 才能平滑圆角。"""
        radius = float(getattr(self, "_window_corner_radius", 0) or 0)
        if radius <= 0 or self.is_chrome_maximized():
            self.clearMask()
            return
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0:
            return
        self.setMask(_build_antialiased_round_bitmap(width, height, radius))

    def is_chrome_maximized(self) -> bool:
        if self._chrome_maximized:
            return True
        if self.isMaximized():
            return True
        return self._geometry_matches_available_screen()

    def _geometry_matches_available_screen(self) -> bool:
        screen = self.screen()
        if screen is None:
            return False
        available = screen.availableGeometry()
        geo = self.geometry()
        return (
            abs(geo.x() - available.x()) <= self._GEOMETRY_TOLERANCE
            and abs(geo.y() - available.y()) <= self._GEOMETRY_TOLERANCE
            and abs(geo.width() - available.width()) <= self._GEOMETRY_TOLERANCE
            and abs(geo.height() - available.height()) <= self._GEOMETRY_TOLERANCE
        )

    def toggle_chrome_maximize(self) -> None:
        self._finish_resize()
        self._clear_resize_cursor()
        if self.isFullScreen():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowFullScreen)
            self._chrome_maximized = False
            self._schedule_chrome_ui_sync()
            return

        if self.is_chrome_maximized():
            self._restore_chrome_geometry()
        else:
            self._apply_chrome_maximize()
        self._schedule_chrome_ui_sync()

    def _apply_chrome_maximize(self) -> None:
        if not self.isMaximized() and not self._chrome_maximized:
            self._chrome_normal_geometry = QRect(self.geometry())

        screen = self.screen()
        if screen is not None:
            self.setGeometry(screen.availableGeometry())
        else:
            self.showMaximized()
        self._chrome_maximized = True

    def _clamp_geometry_to_screen(self, geo: QRect) -> QRect:
        screen = self.screen()
        if screen is None:
            return geo
        available = screen.availableGeometry()
        width = min(max(geo.width(), self.minimumWidth()), available.width())
        height = min(max(geo.height(), self.minimumHeight()), available.height())
        x = max(available.x(), min(geo.x(), available.right() - width + 1))
        y = max(available.y(), min(geo.y(), available.bottom() - height + 1))
        return QRect(x, y, width, height)

    def _restore_chrome_geometry(self) -> None:
        self._chrome_maximized = False
        if self.isMaximized():
            state = self.windowState() & ~Qt.WindowState.WindowMaximized
            self.setWindowState(state)

        saved = self._chrome_normal_geometry
        if saved is not None and saved.isValid() and saved.width() > 0 and saved.height() > 0:
            self.setGeometry(self._clamp_geometry_to_screen(saved))
        else:
            self.showNormal()

    def _schedule_chrome_ui_sync(self) -> None:
        if self._chrome_ui_sync_scheduled:
            return
        self._chrome_ui_sync_scheduled = True
        QTimer.singleShot(0, self._finish_chrome_ui_sync)

    def _finish_chrome_ui_sync(self) -> None:
        self._chrome_ui_sync_scheduled = False
        self._chrome_maximized = self.is_chrome_maximized()
        self.sync_window_chrome_buttons()

    def sync_window_chrome_buttons(self) -> None:
        """子类可覆盖；默认更新各页标题栏最大化按钮文案。"""

    def window_chrome_hit_regions(self) -> list[QRect]:
        """返回窗口控制按钮的全局点击区域，供蒙版层排除拦截。"""
        from components.window_controls import WindowControls

        regions: list[QRect] = []
        for controls in self.findChildren(WindowControls):
            if not controls.isVisible() or not controls.isEnabled():
                continue
            ancestor = controls.parentWidget()
            visible = True
            while ancestor is not None and ancestor is not self:
                if not ancestor.isVisible():
                    visible = False
                    break
                ancestor = ancestor.parentWidget()
            if not visible:
                continue
            top_left = controls.mapToGlobal(QPoint(0, 0))
            rect = QRect(top_left, controls.size())
            regions.append(rect.adjusted(-2, -2, 2, 2))
        return regions

    def clear_window_chrome_hover(self) -> None:
        """弹窗蒙版显示时清除控制钮 hover 高亮。"""
        from components.window_controls import WindowControls

        leave = QEvent(QEvent.Type.Leave)
        for controls in self.findChildren(WindowControls):
            for btn in (controls.minimize_btn, controls.maximize_btn, controls.close_btn):
                QApplication.sendEvent(btn, leave)
                btn.update()

    def _restore_before_title_drag(self, global_pos: QPoint) -> None:
        """最大化状态下拖标题栏：先还原，光标在标题栏上的相对位置尽量保持。"""
        saved = self._chrome_normal_geometry
        if saved is None or not saved.isValid() or saved.width() <= 0:
            saved = QRect(self.pos().x(), self.pos().y(), max(self.width(), 980), max(self.height(), 640))

        ratio = 0.5
        if self.width() > 0:
            local_x = global_pos.x() - self.frameGeometry().x()
            ratio = max(0.0, min(1.0, local_x / self.width()))

        self._chrome_maximized = False
        state = self.windowState() & ~Qt.WindowState.WindowMaximized
        self.setWindowState(state)

        new_x = global_pos.x() - int(saved.width() * ratio)
        screen = self.screen()
        if screen is not None:
            available = screen.availableGeometry()
            new_x = max(available.x(), min(new_x, available.right() - saved.width() + 1))
            new_y = max(available.y(), min(saved.y(), available.bottom() - saved.height() + 1))
        else:
            new_y = saved.y()

        self.setGeometry(new_x, new_y, saved.width(), saved.height())
        self._schedule_chrome_ui_sync()

    def _ensure_resize_event_filter(self) -> None:
        if self._resize_filter_installed:
            return
        app = QApplication.instance()
        if app is None:
            return
        app.installEventFilter(self)
        self._resize_filter_installed = True

    def _teardown_resize_event_filter(self) -> None:
        if not self._resize_filter_installed:
            return
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self._resize_filter_installed = False

    def _can_edge_resize(self) -> bool:
        if not self.isVisible() or self.isMinimized():
            return False
        if self.isFullScreen() or self.is_chrome_maximized():
            return False
        return True

    def _is_event_in_window_tree(self, watched: QObject) -> bool:
        widget = watched if isinstance(watched, QWidget) else None
        while widget is not None:
            if widget is self:
                return True
            widget = widget.parentWidget()
        return False

    def _hit_test_resize_edge(self, local_pos: QPointF | QPoint) -> Qt.Edge:
        margin = self._resize_margin
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0:
            return Qt.Edge(0)

        x = local_pos.x()
        y = local_pos.y()
        edges = Qt.Edge(0)
        if x <= margin:
            edges |= Qt.Edge.LeftEdge
        if x >= width - margin - 1:
            edges |= Qt.Edge.RightEdge
        if y <= margin:
            edges |= Qt.Edge.TopEdge
        if y >= height - margin - 1:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _resize_edge_at_global(self, global_pos: QPoint) -> Qt.Edge:
        if not self.isVisible():
            return Qt.Edge(0)
        return self._hit_test_resize_edge(self.mapFromGlobal(global_pos))

    @staticmethod
    def _cursor_for_resize_edges(edges: Qt.Edge) -> Qt.CursorShape:
        if edges in (
            Qt.Edge.TopEdge | Qt.Edge.LeftEdge,
            Qt.Edge.BottomEdge | Qt.Edge.RightEdge,
        ):
            return Qt.CursorShape.SizeFDiagCursor
        if edges in (
            Qt.Edge.TopEdge | Qt.Edge.RightEdge,
            Qt.Edge.BottomEdge | Qt.Edge.LeftEdge,
        ):
            return Qt.CursorShape.SizeBDiagCursor
        if edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge):
            return Qt.CursorShape.SizeHorCursor
        if edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge):
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def _update_resize_cursor(self, edges: Qt.Edge) -> None:
        if not edges:
            self._clear_resize_cursor()
            return
        if edges == self._resize_cursor_edges:
            return
        self._resize_cursor_edges = edges
        self.setCursor(self._cursor_for_resize_edges(edges))

    def _clear_resize_cursor(self) -> None:
        if not self._resize_cursor_edges:
            return
        self._resize_cursor_edges = Qt.Edge(0)
        self.unsetCursor()

    def _begin_resize(self, edges: Qt.Edge, global_pos: QPoint) -> None:
        self.window_state = WindowState.RESIZING
        self._resize_edges = edges
        self._resize_start_global = global_pos
        self._resize_start_geometry = QRect(self.geometry())
        self._title_drag_restore_global = None
        self.grabMouse()
        self._update_resize_cursor(edges)

    def _finish_resize(self) -> None:
        if self.window_state != WindowState.RESIZING:
            return
        self.window_state = WindowState.NORMAL
        self._resize_edges = Qt.Edge(0)
        if self.mouseGrabber() is self:
            self.releaseMouse()
        self._clear_resize_cursor()
        if not self.is_chrome_maximized():
            self._chrome_normal_geometry = QRect(self.geometry())

    def _clamp_resize_geometry(self, geo: QRect, edges: Qt.Edge) -> QRect:
        screen = self.screen()
        if screen is None:
            return geo

        available = screen.availableGeometry()
        min_w = max(self.minimumWidth(), 1)
        min_h = max(self.minimumHeight(), 1)

        left = geo.left()
        top = geo.top()
        right = geo.right()
        bottom = geo.bottom()
        width = max(min_w, min(right - left + 1, available.width()))
        height = max(min_h, min(bottom - top + 1, available.height()))

        if edges & Qt.Edge.LeftEdge:
            right = min(available.right(), max(right, available.x() + width - 1))
            left = right - width + 1
        else:
            left = max(available.x(), min(left, available.right() - width + 1))
            right = left + width - 1

        if edges & Qt.Edge.TopEdge:
            bottom = min(available.bottom(), max(bottom, available.y() + height - 1))
            top = bottom - height + 1
        else:
            top = max(available.y(), min(top, available.bottom() - height + 1))
            bottom = top + height - 1

        return QRect(left, top, width, height)

    def _perform_resize(self, global_pos: QPoint) -> None:
        delta = global_pos - self._resize_start_global
        start = self._resize_start_geometry
        edges = self._resize_edges

        left = start.left()
        top = start.top()
        right = start.right()
        bottom = start.bottom()
        min_w = self.minimumWidth()
        min_h = self.minimumHeight()

        if edges & Qt.Edge.LeftEdge:
            left = min(left + delta.x(), right - min_w + 1)
        if edges & Qt.Edge.RightEdge:
            right = max(right + delta.x(), left + min_w - 1)
        if edges & Qt.Edge.TopEdge:
            top = min(top + delta.y(), bottom - min_h + 1)
        if edges & Qt.Edge.BottomEdge:
            bottom = max(bottom + delta.y(), top + min_h - 1)

        self.setGeometry(self._clamp_resize_geometry(QRect(left, top, right - left + 1, bottom - top + 1), edges))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if self.window_state == WindowState.RESIZING:
            if event.type() == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
                self._perform_resize(event.globalPosition().toPoint())
                return True
            if (
                event.type() == QEvent.Type.MouseButtonRelease
                and isinstance(event, QMouseEvent)
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self._finish_resize()
                return True
            return False

        if not self._can_edge_resize():
            if self._resize_cursor_edges and self._is_event_in_window_tree(watched):
                self._clear_resize_cursor()
            return False

        if event.type() == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            if not self._is_event_in_window_tree(watched):
                return False
            edges = self._resize_edge_at_global(event.globalPosition().toPoint())
            self._update_resize_cursor(edges)
            return False

        if (
            event.type() == QEvent.Type.MouseButtonPress
            and isinstance(event, QMouseEvent)
            and event.button() == Qt.MouseButton.LeftButton
            and self._is_event_in_window_tree(watched)
        ):
            edges = self._resize_edge_at_global(event.globalPosition().toPoint())
            if edges:
                self._begin_resize(edges, event.globalPosition().toPoint())
                return True

        return False

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == QEvent.Type.WindowStateChange:
            state = self.windowState()
            if state & Qt.WindowState.WindowFullScreen:
                self._chrome_maximized = False
            elif state & Qt.WindowState.WindowMaximized:
                self._chrome_maximized = True
            elif not self._geometry_matches_available_screen():
                self._chrome_maximized = False
            if not self._can_edge_resize():
                self._finish_resize()
                self._clear_resize_cursor()
            self._schedule_chrome_ui_sync()
        super().changeEvent(event)
        self._sync_window_round_mask()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._finish_resize()
        self._clear_resize_cursor()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._finish_resize()
        self._teardown_resize_event_filter()
        super().closeEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.window_state != WindowState.RESIZING:
            self._clear_resize_cursor()
        super().leaveEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_window_round_mask()

    def resizeEvent(self, event) -> None:  # noqa: N802
        if self._chrome_maximized and not self._geometry_matches_available_screen():
            self._chrome_maximized = False
            self._schedule_chrome_ui_sync()
        super().resizeEvent(event)
        self._sync_window_round_mask()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._can_edge_resize():
            edges = self._hit_test_resize_edge(event.position())
            if edges:
                self._begin_resize(edges, event.globalPosition().toPoint())
                event.accept()
                return

        if (
            event.button() == Qt.MouseButton.LeftButton
            and event.position().y() <= self._drag_height
        ):
            # 全屏时顶栏区域单击不退出全屏/缩小窗口
            if self.isFullScreen():
                super().mousePressEvent(event)
                return

            global_pos = event.globalPosition().toPoint()
            if self.is_chrome_maximized():
                self._title_drag_restore_global = global_pos
            else:
                self._title_drag_restore_global = None
            self.window_state = WindowState.DRAGGING
            self.drag_start_pos = global_pos
            self.window_start_pos = self.pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self.window_state == WindowState.RESIZING:
            self._perform_resize(event.globalPosition().toPoint())
            event.accept()
            return

        if self.window_state == WindowState.DRAGGING:
            global_pos = event.globalPosition().toPoint()
            if self._title_drag_restore_global is not None:
                moved = (global_pos - self._title_drag_restore_global).manhattanLength()
                if moved >= QApplication.startDragDistance() and self.is_chrome_maximized():
                    self._restore_before_title_drag(self._title_drag_restore_global)
                    self._title_drag_restore_global = None
                    self.window_start_pos = self.pos()
            self.move(
                self.window_start_pos
                + global_pos
                - self.drag_start_pos
            )
            event.accept()
            return

        if self._can_edge_resize():
            edges = self._hit_test_resize_edge(event.position())
            self._update_resize_cursor(edges)

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self.window_state == WindowState.RESIZING:
                self._finish_resize()
            self.window_state = WindowState.NORMAL
            self._title_drag_restore_global = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= self._drag_height:
            self.toggle_chrome_maximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
