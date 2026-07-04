from PyQt6.QtWidgets import QWidget, QApplication
from PyQt6.QtCore import Qt, QPoint, QEvent, QSize, QTimer, QRect
from PyQt6.QtGui import QPainter, QPainterPath, QCursor
from enum import Enum
from utils.logger import global_logger

class WindowState(Enum):
    NORMAL = 0
    DRAGGING = 1
    RESIZING = 2

class ResizeDirection(Enum):
    NONE = 0
    LEFT = 1
    RIGHT = 2
    TOP = 3
    BOTTOM = 4
    TOP_LEFT = 5
    TOP_RIGHT = 6
    BOTTOM_LEFT = 7
    BOTTOM_RIGHT = 8

class WindowBase(QWidget):
    def __init__(self):
        super().__init__()

        # 拖动相关属性
        self.drag_start_pos = QPoint()
        self.window_start_pos = QPoint()
        self.window_start_size = QSize()

        # 窗口状态跟踪
        self.window_state = WindowState.NORMAL

        # 调整大小相关属性
        self.resize_direction = ResizeDirection.NONE
        self.resize_margin = 5  # 边缘检测的宽度
        self._edge_hover_override_active = False

        # 绘制缓存
        self.painter_path_cache = None
        self.cache_size = None
        self._cached_corner_radius: int | None = None

        # 最大化前保存的正常几何（无边框窗口还原时使用）
        self._chrome_normal_geometry: QRect | None = None
        self._chrome_visual_key: tuple | None = None
        self._chrome_toggle_guard = False

    def _fixed_resize_blocked(self):
        return self.isMaximized() or self.isFullScreen()

    def _window_corner_radius(self) -> int:
        return 0 if self._fixed_resize_blocked() else 10

    def _chrome_visual_cache_key(self) -> tuple:
        try:
            from utils.theme_palette import is_app_dark

            dark = is_app_dark()
        except Exception:
            dark = False
        return (self._fixed_resize_blocked(), dark)

    def update_window_corner_chrome(self, *, force: bool = False) -> None:
        """最大化/还原时同步主窗口圆角（QSS + 自绘背景）。"""
        cache_key = self._chrome_visual_cache_key()
        if not force and getattr(self, "_chrome_visual_key", None) == cache_key:
            return

        self._chrome_visual_key = cache_key
        maximized = cache_key[0]
        try:
            from utils.theme_styles import main_window_chrome_stylesheet

            self.setStyleSheet(main_window_chrome_stylesheet(maximized=maximized))
        except Exception:
            from utils.style_manager import global_style_manager

            self.setStyleSheet(global_style_manager.get_style("window", "main_window"))
        self.painter_path_cache = None
        self.cache_size = None
        self._cached_corner_radius = self._window_corner_radius()
        self.update()

    def _restore_normal_geometry_if_saved(self) -> None:
        """无边框窗口 showNormal 后恢复最大化前的几何，避免额外 layout 抖动。"""
        geom = self._chrome_normal_geometry
        if geom is None or not geom.isValid() or geom.isEmpty():
            return

        def _apply() -> None:
            if self.isMaximized() or self.isFullScreen():
                return
            self.setGeometry(geom)

        QTimer.singleShot(0, _apply)

    def toggle_chrome_maximize(self):
        """切换最大化 / 退出全屏（窗口控制钮与标题栏双击的统一入口）。"""
        if getattr(self, "_chrome_toggle_guard", False):
            return

        self._chrome_toggle_guard = True
        QTimer.singleShot(250, lambda: setattr(self, "_chrome_toggle_guard", False))

        self._end_window_interaction()
        if self.isFullScreen():
            self.showNormal()
            self._restore_normal_geometry_if_saved()
        elif self.isMaximized():
            self.showNormal()
            self._restore_normal_geometry_if_saved()
        else:
            geom = self.geometry()
            if geom.isValid() and not geom.isEmpty():
                self._chrome_normal_geometry = QRect(geom)
            self.showMaximized()

        self.update_window_corner_chrome()
        self._sync_window_chrome_now()
        self._schedule_chrome_sync()

    def minimize_chrome_window(self):
        """最小化主窗口（窗口控制钮统一入口）。"""
        self._end_window_interaction()
        self.showMinimized()
        self._sync_window_chrome_now()
        self._schedule_chrome_sync()

    def _sync_window_chrome_now(self) -> None:
        """立即同步窗口控制钮（不等待防抖），避免图标滞后导致重复点击。"""
        sync = getattr(self, "_sync_window_chrome", None)
        if callable(sync):
            sync()

    def _schedule_chrome_sync(self):
        """在状态变更后同步各页签栏上的窗口控制按钮（防抖合并）。"""
        sync = getattr(self, '_sync_window_chrome', None)
        if not callable(sync):
            return
        timer = getattr(self, '_chrome_sync_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(sync)
            self._chrome_sync_timer = timer
        timer.start(50)

    def _effective_min_width(self):
        return max(200, self.minimumWidth())

    def _effective_min_height(self):
        return max(200, self.minimumHeight())

    def _clear_edge_hover_override(self):
        if self._edge_hover_override_active:
            QApplication.restoreOverrideCursor()
            self._edge_hover_override_active = False

    def _cursor_shape_for_direction(self, direction):
        if direction == ResizeDirection.TOP_LEFT or direction == ResizeDirection.BOTTOM_RIGHT:
            return Qt.CursorShape.SizeFDiagCursor
        if direction == ResizeDirection.TOP_RIGHT or direction == ResizeDirection.BOTTOM_LEFT:
            return Qt.CursorShape.SizeBDiagCursor
        if direction == ResizeDirection.LEFT or direction == ResizeDirection.RIGHT:
            return Qt.CursorShape.SizeHorCursor
        if direction == ResizeDirection.TOP or direction == ResizeDirection.BOTTOM:
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def _resize_direction_at_client_pos(self, pos):
        """根据客户区坐标返回缩放方向（无副作用）。"""
        x, y = pos.x(), pos.y()
        width, height = self.width(), self.height()
        margin = self.resize_margin

        if x < margin and y < margin:
            return ResizeDirection.TOP_LEFT
        if x > width - margin and y < margin:
            return ResizeDirection.TOP_RIGHT
        if x < margin and y > height - margin:
            return ResizeDirection.BOTTOM_LEFT
        if x > width - margin and y > height - margin:
            return ResizeDirection.BOTTOM_RIGHT
        if x < margin:
            return ResizeDirection.LEFT
        if x > width - margin:
            return ResizeDirection.RIGHT
        if y < margin:
            return ResizeDirection.TOP
        if y > height - margin:
            return ResizeDirection.BOTTOM
        return ResizeDirection.NONE

    def _end_window_interaction(self):
        had_interaction = self.window_state != WindowState.NORMAL
        self.window_state = WindowState.NORMAL
        self.resize_direction = ResizeDirection.NONE
        self._clear_edge_hover_override()
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        if had_interaction and self.mouseGrabber() is self:
            self.releaseMouse()

    def try_start_resize_at_global_point(self, global_point):
        """
        从屏幕坐标尝试开始边缘缩放（供子控件区域上的应用级 eventFilter 调用）。
        若已开始缩放则返回 True，表示可吞掉原按下事件。
        """
        if self._fixed_resize_blocked() or self.window_state != WindowState.NORMAL:
            return False
        client = self.mapFromGlobal(global_point)
        if not self.rect().contains(client):
            return False
        direction = self._resize_direction_at_client_pos(client)
        if direction == ResizeDirection.NONE:
            return False
        self._clear_edge_hover_override()
        self.resize_direction = direction
        self.window_state = WindowState.RESIZING
        self.drag_start_pos = QPoint(global_point)
        self.window_start_pos = self.pos()
        self.window_start_size = self.size()
        self.grabMouse()
        return True

    def sync_resize_hover_from_global_point(self, global_point):
        """
        根据全局坐标更新边缘悬停光标（NORMAL 态；供 eventFilter 在子控件上移动时调用）。
        """
        if self.window_state != WindowState.NORMAL:
            return
        client = self.mapFromGlobal(global_point)
        if not self.rect().contains(client):
            self._update_cursor_leave_hover_zone()
            return
        self._update_cursor(client)

    def _update_cursor_leave_hover_zone(self):
        """鼠标不在客户区内时清除边缘悬停反馈。"""
        if self.window_state != WindowState.NORMAL:
            return
        self.resize_direction = ResizeDirection.NONE
        self._clear_edge_hover_override()
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

    def mousePressEvent(self, event):
        """鼠标按下事件，用于窗口拖动和调整大小"""
        self._update_cursor(event.pos())
        if self.resize_direction != ResizeDirection.NONE and event.button() == Qt.MouseButton.LeftButton:
            self.window_state = WindowState.RESIZING
            self.drag_start_pos = event.globalPosition().toPoint()
            self.window_start_pos = self.pos()
            self.window_start_size = self.size()
            self._clear_edge_hover_override()
            self.grabMouse()
        elif (event.button() == Qt.MouseButton.LeftButton and
              event.pos().y() < 30 and
              not self._fixed_resize_blocked()):
            self.window_state = WindowState.DRAGGING
            self.drag_start_pos = event.globalPosition().toPoint()
            self.window_start_pos = self.pos()
            self._clear_edge_hover_override()
            self.grabMouse()

    def mouseMoveEvent(self, event):
        """鼠标移动事件，用于窗口拖动和调整大小"""
        if self.window_state == WindowState.DRAGGING:
            current_pos = event.globalPosition().toPoint()
            delta_pos = current_pos - self.drag_start_pos
            self.move(self.window_start_pos + delta_pos)
        elif self.window_state == WindowState.RESIZING:
            self._resize_window(event)
        else:
            self._update_cursor(event.pos())

    def mouseReleaseEvent(self, event):
        """鼠标释放事件，结束窗口拖动和调整大小"""
        if event.button() == Qt.MouseButton.LeftButton:
            self._end_window_interaction()

    def changeEvent(self, event):
        """窗口状态变化事件处理"""
        if event.type() == QEvent.Type.WindowStateChange:
            self._end_window_interaction()
            self.update_window_corner_chrome()
            self._sync_window_chrome_now()
            self._schedule_chrome_sync()
        super().changeEvent(event)

    def event(self, event):
        """处理应用程序级事件"""
        if event.type() == QEvent.Type.ApplicationDeactivate:
            if self.window_state != WindowState.NORMAL:
                self._end_window_interaction()
            else:
                self._update_cursor_leave_hover_zone()
        if event.type() == QEvent.Type.ApplicationActivate:
            if self.isMinimized():
                self.showNormal()
                self.raise_()
                self.activateWindow()
                self._schedule_chrome_sync()
        return super().event(event)

    def showEvent(self, event):
        """窗口显示事件"""
        super().showEvent(event)

    def hideEvent(self, event):
        """窗口隐藏事件"""
        self._end_window_interaction()
        super().hideEvent(event)

    def leaveEvent(self, event):
        """鼠标离开窗口事件：仅在未拖动/缩放时清除边缘悬停状态，避免缩放中清空方向。"""
        if self.window_state == WindowState.NORMAL:
            self._update_cursor_leave_hover_zone()
        super().leaveEvent(event)

    def _update_cursor(self, pos):
        """根据鼠标位置更新指针（NORMAL 态下边缘使用 override，便于在子控件上方显示）。"""
        if self._fixed_resize_blocked() or self.window_state != WindowState.NORMAL:
            self.resize_direction = ResizeDirection.NONE
            self._clear_edge_hover_override()
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            return

        direction = self._resize_direction_at_client_pos(pos)
        self.resize_direction = direction
        self._clear_edge_hover_override()
        if direction == ResizeDirection.NONE:
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        else:
            QApplication.setOverrideCursor(QCursor(self._cursor_shape_for_direction(direction)))
            self._edge_hover_override_active = True

    def _resize_window(self, event):
        """根据调整方向调整窗口大小"""
        self._resize_window_at_global(event.globalPosition().toPoint())

    def _resize_window_at_global(self, global_point):
        delta = global_point - self.drag_start_pos
        start_pos = self.window_start_pos
        start_size = self.window_start_size
        min_w = self._effective_min_width()
        min_h = self._effective_min_height()

        new_x = start_pos.x()
        new_y = start_pos.y()
        new_width = start_size.width()
        new_height = start_size.height()
        direction = self.resize_direction

        if direction == ResizeDirection.LEFT:
            new_width = max(min_w, start_size.width() - delta.x())
            new_x = start_pos.x() + start_size.width() - new_width
        elif direction == ResizeDirection.RIGHT:
            new_width = max(min_w, start_size.width() + delta.x())
        elif direction == ResizeDirection.TOP:
            new_height = max(min_h, start_size.height() - delta.y())
            new_y = start_pos.y() + start_size.height() - new_height
        elif direction == ResizeDirection.BOTTOM:
            new_height = max(min_h, start_size.height() + delta.y())
        elif direction == ResizeDirection.TOP_LEFT:
            new_width = max(min_w, start_size.width() - delta.x())
            new_height = max(min_h, start_size.height() - delta.y())
            new_x = start_pos.x() + start_size.width() - new_width
            new_y = start_pos.y() + start_size.height() - new_height
        elif direction == ResizeDirection.TOP_RIGHT:
            new_width = max(min_w, start_size.width() + delta.x())
            new_height = max(min_h, start_size.height() - delta.y())
            new_y = start_pos.y() + start_size.height() - new_height
        elif direction == ResizeDirection.BOTTOM_LEFT:
            new_width = max(min_w, start_size.width() - delta.x())
            new_height = max(min_h, start_size.height() + delta.y())
            new_x = start_pos.x() + start_size.width() - new_width
        elif direction == ResizeDirection.BOTTOM_RIGHT:
            new_width = max(min_w, start_size.width() + delta.x())
            new_height = max(min_h, start_size.height() + delta.y())
        elif direction == ResizeDirection.NONE:
            return

        self.setGeometry(new_x, new_y, new_width, new_height)

    def paintEvent(self, event):
        """绘制窗口背景；最大化/全屏时为直角，否则圆角。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        current_size = self.size()
        radius = self._window_corner_radius()
        if (
            self.painter_path_cache is None
            or self.cache_size != current_size
            or self._cached_corner_radius != radius
        ):
            self.painter_path_cache = QPainterPath()
            rect = self.rect()
            if radius > 0:
                self.painter_path_cache.addRoundedRect(
                    rect.x(), rect.y(), rect.width(), rect.height(), radius, radius
                )
            else:
                self.painter_path_cache.addRect(
                    rect.x(), rect.y(), rect.width(), rect.height()
                )
            self.cache_size = current_size
            self._cached_corner_radius = radius

        painter.fillPath(self.painter_path_cache, self.palette().brush(self.backgroundRole()))

    def cleanup(self):
        """
        清理窗口基础资源（子类 MainWindow.cleanup 负责业务管理器）
        """
        try:
            global_logger.debug("开始清理窗口基础资源")

            self._end_window_interaction()
            self.painter_path_cache = None

            global_logger.debug("窗口基础资源清理完成")
        except Exception as e:
            global_logger.error(f"清理窗口基础资源失败: {e}")
