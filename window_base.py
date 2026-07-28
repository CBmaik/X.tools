from PyQt6.QtWidgets import QWidget, QApplication
from PyQt6.QtCore import Qt, QPoint, QEvent, QSize, QTimer, QRect, QRectF
from PyQt6.QtGui import QColor, QCursor, QPainter, QPainterPath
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
        self._cached_shadow_pad: int | None = None

        # 最大化前保存的正常几何（无边框窗口还原时使用）
        self._chrome_normal_geometry: QRect | None = None
        self._chrome_visual_key: tuple | None = None
        self._chrome_toggle_guard = False
        # 最大化标题栏拖拽还原（按下后超阈值再 unsnap）
        self._pending_unsnap = False
        self._title_drag_armed = False
        self._unsnap_press_global = QPoint()
        self._unsnap_offset_x_ratio = 0.5
        self._unsnap_drag_threshold_px = 8
        # changeEvent 与 toggle 去重：toggle 路径已同步 chrome 时跳过一轮
        self._chrome_sync_from_toggle = False

    def _fixed_resize_blocked(self):
        return self.isMaximized() or self.isFullScreen()

    def _window_corner_radius(self) -> int:
        return 0 if self._fixed_resize_blocked() else 10

    def _chrome_shadow_pad(self) -> int:
        """最大化/全屏无投影边距；普通窗口用 window shadow pad。"""
        if self._fixed_resize_blocked():
            return 0
        try:
            from utils.design_tokens import shadow_spec
            from utils.theme_palette import is_app_dark

            return int(shadow_spec("window", dark=is_app_dark())["pad"])
        except Exception:
            return 8

    def _chrome_shadow_spec(self):
        try:
            from utils.design_tokens import shadow_spec
            from utils.theme_palette import is_app_dark

            return shadow_spec("window", dark=is_app_dark())
        except Exception:
            return {"pad": 8, "blur_steps": 6, "offset_y": 2, "alpha": 55}

    def _sync_chrome_content_margins(self) -> None:
        """内容布局避开阴影带。"""
        pad = self._chrome_shadow_pad()
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(pad, pad, pad, pad)

    def _chrome_visual_cache_key(self) -> tuple:
        try:
            from utils.theme_palette import is_app_dark

            dark = is_app_dark()
        except Exception:
            dark = False
        pad = 0 if self._fixed_resize_blocked() else 8
        try:
            from utils.design_tokens import shadow_spec

            pad = int(shadow_spec("window", dark=dark)["pad"])
            if self._fixed_resize_blocked():
                pad = 0
        except Exception:
            pass
        return (self._fixed_resize_blocked(), dark, pad)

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
        self._cached_shadow_pad = None
        self._sync_chrome_content_margins()
        self.update()

    def _save_normal_geometry(self) -> None:
        geom = self.geometry()
        if geom.isValid() and not geom.isEmpty():
            self._chrome_normal_geometry = QRect(geom)

    def _apply_saved_normal_geometry(self) -> None:
        """showNormal 后同步恢复最大化前几何（避免 singleShot 与 resize 竞态）。"""
        geom = self._chrome_normal_geometry
        if geom is None or not geom.isValid() or geom.isEmpty():
            return
        if self.isMaximized() or self.isFullScreen():
            return
        self.setGeometry(geom)

    def _apply_chrome_after_state_change(self) -> None:
        """状态变化后统一更新圆角/按钮并调度布局 settle。"""
        self.update_window_corner_chrome()
        self._sync_window_chrome_now()
        self._schedule_chrome_sync()
        schedule_settle = getattr(self, "_schedule_window_layout_settle", None)
        if callable(schedule_settle):
            schedule_settle()

    def _enter_maximized(self) -> None:
        """进入最大化（保存普通几何）。"""
        if self.isMaximized() and not self.isFullScreen():
            return
        self._end_window_interaction()
        self._cancel_pending_unsnap()
        if not self.isMaximized() and not self.isFullScreen():
            self._save_normal_geometry()
        # 先标记，避免 showMaximized 同步触发的 changeEvent 重复 sync
        self._chrome_sync_from_toggle = True
        self.showMaximized()
        self._apply_chrome_after_state_change()

    def _leave_maximized(self, *, geometry: QRect | None = None) -> None:
        """退出最大化/全屏并恢复几何。"""
        self._end_window_interaction()
        self._cancel_pending_unsnap()
        was_fixed = self.isMaximized() or self.isFullScreen()
        # 先标记，避免 showNormal 同步触发的 changeEvent 重复 sync
        self._chrome_sync_from_toggle = True
        if was_fixed:
            self.showNormal()
        if geometry is not None and geometry.isValid() and not geometry.isEmpty():
            self._chrome_normal_geometry = QRect(geometry)
            if not self.isMaximized() and not self.isFullScreen():
                self.setGeometry(geometry)
        else:
            self._apply_saved_normal_geometry()
        self._apply_chrome_after_state_change()

    def enter_chrome_maximized(self) -> None:
        """外部（如右侧面板展开）恢复最大化的统一入口。"""
        if getattr(self, "_chrome_toggle_guard", False):
            return
        if self.isMaximized() and not self.isFullScreen():
            self._apply_chrome_after_state_change()
            return
        self._chrome_toggle_guard = True
        QTimer.singleShot(250, lambda: setattr(self, "_chrome_toggle_guard", False))
        self._enter_maximized()

    def toggle_chrome_maximize(self):
        """切换最大化 / 退出全屏（窗口控制钮与标题栏双击的统一入口）。"""
        if getattr(self, "_chrome_toggle_guard", False):
            return

        self._chrome_toggle_guard = True
        QTimer.singleShot(250, lambda: setattr(self, "_chrome_toggle_guard", False))

        if self.isFullScreen() or self.isMaximized():
            self._leave_maximized()
        else:
            self._enter_maximized()

    def minimize_chrome_window(self):
        """最小化主窗口（窗口控制钮统一入口）。"""
        self._end_window_interaction()
        self._cancel_pending_unsnap()
        self.showMinimized()
        self._sync_window_chrome_now()
        self._schedule_chrome_sync()

    def _cancel_pending_unsnap(self) -> None:
        self._pending_unsnap = False
        self._title_drag_armed = False

    def arm_title_drag_at_global(self, global_point: QPoint) -> bool:
        """标题栏按下武装拖拽（不吞事件、不 grab，保证双击仍可用）。"""
        if self.window_state != WindowState.NORMAL:
            return False
        if self.isFullScreen():
            return False
        self._clear_edge_hover_override()
        frame = self.frameGeometry()
        width = max(1, frame.width())
        offset_x = global_point.x() - frame.x()
        self._unsnap_offset_x_ratio = max(0.0, min(1.0, offset_x / float(width)))
        self._unsnap_press_global = QPoint(global_point)
        self._title_drag_armed = True
        # 最大化：超阈值再 unsnap；普通：超阈值再进入 DRAGGING
        self._pending_unsnap = bool(self.isMaximized())
        return True

    def try_begin_title_drag_at_global(self, global_point: QPoint) -> bool:
        """兼容旧名：武装标题栏拖拽，不立即 grab。"""
        return self.arm_title_drag_at_global(global_point)

    def update_title_drag_at_global(self, global_point: QPoint) -> bool:
        """标题栏拖动：武装态超阈值后进入拖拽；最大化则先还原。"""
        if self.window_state == WindowState.DRAGGING:
            delta_pos = global_point - self.drag_start_pos
            self.move(self.window_start_pos + delta_pos)
            return True

        if not getattr(self, "_title_drag_armed", False) and not self._pending_unsnap:
            return False

        delta = global_point - self._unsnap_press_global
        if abs(delta.x()) < self._unsnap_drag_threshold_px and abs(
            delta.y()
        ) < self._unsnap_drag_threshold_px:
            return False

        if self.isMaximized() or self._pending_unsnap:
            geom = self._chrome_normal_geometry
            if geom is None or not geom.isValid() or geom.isEmpty():
                geom = QRect(self.geometry())
                avail = QApplication.primaryScreen()
                if avail is not None:
                    ag = avail.availableGeometry()
                    w = min(max(geom.width(), 800), ag.width())
                    h = min(max(geom.height(), 600), ag.height())
                    geom = QRect(0, 0, w, h)
            restored = QRect(geom)
            new_x = int(global_point.x() - restored.width() * self._unsnap_offset_x_ratio)
            new_y = int(global_point.y() - 12)
            screen = QApplication.screenAt(global_point)
            if screen is None:
                screen = QApplication.primaryScreen()
            if screen is not None:
                ag = screen.availableGeometry()
                new_x = max(ag.left(), min(new_x, ag.right() - restored.width()))
                new_y = max(ag.top(), min(new_y, ag.bottom() - 40))
            restored.moveTo(new_x, new_y)
            self._pending_unsnap = False
            self._title_drag_armed = False
            self._leave_maximized(geometry=restored)
            self.window_state = WindowState.DRAGGING
            self.drag_start_pos = QPoint(global_point)
            self.window_start_pos = self.pos()
            self.grabMouse()
            return True

        # 普通窗口：超阈值进入拖拽
        self._title_drag_armed = False
        self.window_state = WindowState.DRAGGING
        self.drag_start_pos = QPoint(self._unsnap_press_global)
        self.window_start_pos = self.pos()
        self.grabMouse()
        delta_pos = global_point - self.drag_start_pos
        self.move(self.window_start_pos + delta_pos)
        return True

    def end_title_drag(self) -> None:
        """标题栏拖拽/武装态结束。"""
        self._cancel_pending_unsnap()
        self._end_window_interaction()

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
            if not self._fixed_resize_blocked():
                self.window_state = WindowState.RESIZING
                self.drag_start_pos = event.globalPosition().toPoint()
                self.window_start_pos = self.pos()
                self.window_start_size = self.size()
                self._clear_edge_hover_override()
                self.grabMouse()
        elif event.button() == Qt.MouseButton.LeftButton:
            pad = self._chrome_shadow_pad()
            y = event.pos().y()
            # 标题拖拽区：阴影带下方约 30px（避开顶边缩放条）；最大化亦可 pending unsnap
            top = pad + (0 if self._fixed_resize_blocked() else self.resize_margin)
            if top <= y < pad + 36:
                self.try_begin_title_drag_at_global(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        """鼠标移动事件，用于窗口拖动和调整大小"""
        global_pos = event.globalPosition().toPoint()
        if (
            getattr(self, "_title_drag_armed", False)
            or self._pending_unsnap
            or self.window_state == WindowState.DRAGGING
        ):
            if self.update_title_drag_at_global(global_pos):
                return
        if self.window_state == WindowState.RESIZING:
            self._resize_window(event)
        else:
            self._update_cursor(event.pos())

    def mouseReleaseEvent(self, event):
        """鼠标释放事件，结束窗口拖动和调整大小"""
        if event.button() == Qt.MouseButton.LeftButton:
            if (
                getattr(self, "_title_drag_armed", False)
                or self._pending_unsnap
                or self.window_state != WindowState.NORMAL
            ):
                self.end_title_drag()
            else:
                self._end_window_interaction()

    def changeEvent(self, event):
        """窗口状态变化事件处理"""
        if event.type() == QEvent.Type.WindowStateChange:
            # toggle/enter/leave 已同步 chrome；此处仅补系统态变化（任务栏等）
            from_toggle = getattr(self, "_chrome_sync_from_toggle", False)
            self._chrome_sync_from_toggle = False
            if not from_toggle:
                self._end_window_interaction()
                self._cancel_pending_unsnap()
                self.update_window_corner_chrome()
                self._sync_window_chrome_now()
                self._schedule_chrome_sync()
                schedule_settle = getattr(self, "_schedule_window_layout_settle", None)
                if callable(schedule_settle):
                    schedule_settle()
            else:
                # 仍结束拖拽/缩放，避免状态残留
                if self.window_state == WindowState.RESIZING:
                    self._end_window_interaction()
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
        """绘制窗口背景；普通态圆角+投影，最大化/全屏铺满直角。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        current_size = self.size()
        radius = self._window_corner_radius()
        pad = self._chrome_shadow_pad()
        if (
            self.painter_path_cache is None
            or self.cache_size != current_size
            or self._cached_corner_radius != radius
            or self._cached_shadow_pad != pad
        ):
            self.painter_path_cache = QPainterPath()
            content = self.rect().adjusted(pad, pad, -pad, -pad)
            if radius > 0:
                self.painter_path_cache.addRoundedRect(
                    float(content.x()),
                    float(content.y()),
                    float(content.width()),
                    float(content.height()),
                    float(radius),
                    float(radius),
                )
            else:
                self.painter_path_cache.addRect(
                    float(content.x()),
                    float(content.y()),
                    float(content.width()),
                    float(content.height()),
                )
            self.cache_size = current_size
            self._cached_corner_radius = radius
            self._cached_shadow_pad = pad

        if pad > 0:
            from utils.chrome_shadow import paint_rounded_drop_shadow

            content = self.rect().adjusted(pad, pad, -pad, -pad)
            paint_rounded_drop_shadow(
                painter,
                QRectF(content),
                float(radius),
                self._chrome_shadow_spec(),
            )

        painter.fillPath(self.painter_path_cache, self._shell_fill_color())

    def _shell_fill_color(self) -> QColor:
        """主窗壳层填充色：用主题画布令牌，避免透明页透出系统白底。"""
        try:
            from utils.design_tokens import color
            from utils.theme_palette import is_app_dark

            return QColor(color("background", dark=is_app_dark()))
        except Exception:
            return QColor(self.palette().color(self.backgroundRole()))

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
