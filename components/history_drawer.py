from PyQt6.QtCore import Qt, QTimer, QEvent, QPoint, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup
from PyQt6.QtGui import QShortcut, QKeySequence, QColor, QPainter
from PyQt6.QtWidgets import QWidget, QVBoxLayout

from utils.logger import global_logger
from utils.theme_palette import is_app_dark, surface_elevated, divider_color


class _Scrim(QWidget):
    """半透明遮罩，点击关闭抽屉。"""

    def __init__(self, host, on_click):
        super().__init__(host)
        self._on_click = on_click
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event):
        if self._on_click is not None:
            try:
                self._on_click()
            except Exception as e:  # noqa: BLE001
                global_logger.debug("HistoryDrawer scrim click handler error: %s", e)
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        if is_app_dark():
            painter.fillRect(self.rect(), QColor(0, 0, 0, 110))
        else:
            painter.fillRect(self.rect(), QColor(0, 0, 0, 70))


class HistoryDrawer(QWidget):
    """右侧滑入抽屉：覆盖 host 右侧 2/3（窄屏 1/2），保留底层内容可见。

    抽屉本身作为 host 的子控件以绝对定位呈现，包含：
      - scrim：全屏半透明遮罩，点击关闭
      - panel：右侧边栏面板，承载实际内容
    调用方通过 build_history_content(drawer.panel, ...) 把内容填进 panel.layout。
    """

    DURATION_ENTER = 260
    DURATION_EXIT = 220
    NARROW_THRESHOLD = 900
    MIN_WIDTH = 420
    HOST_MARGIN = 80

    def __init__(self, host: QWidget):
        super().__init__(host)
        self._host = host
        self._closing = False
        self._closed = False
        self._anim_group = None

        self.setVisible(False)
        self.setGeometry(0, 0, host.width(), host.height())

        self.scrim = _Scrim(self, on_click=self.close_drawer)
        self.scrim.setGeometry(0, 0, host.width(), host.height())
        self.scrim.setVisible(False)

        self.panel = QWidget(self)
        self.panel.setObjectName("HistoryDrawerPanel")
        self.panel.setStyleSheet(self._panel_stylesheet())
        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)
        self.panel.setLayout(panel_layout)
        self.panel.layout = panel_layout
        self.panel.setVisible(False)

        self._esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self.panel)
        self._esc.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._esc.activated.connect(self.close_drawer)

        try:
            host.installEventFilter(self)
        except RuntimeError:
            pass

        if host is not None:
            try:
                host.destroyed.connect(self._on_host_destroyed)
            except RuntimeError:
                pass

    def _panel_stylesheet(self) -> str:
        # Dialogs/drawers must use elevated surface; dark surface_primary is transparent.
        bg = surface_elevated()
        border = divider_color()
        return (
            f"QWidget#HistoryDrawerPanel {{"
            f" background: {bg};"
            f" border-left: 1px solid {border};"
            f" border-top-left-radius: 8px;"
            f" border-bottom-left-radius: 8px;"
            f"}}"
        )

    def apply_theme(self) -> None:
        self.panel.setStyleSheet(self._panel_stylesheet())
        self.panel.update()

    # ---------- geometry ----------
    def _compute_width(self) -> int:
        host_w = max(0, self._host.width())
        if host_w <= 0:
            return self.MIN_WIDTH
        if host_w < self.NARROW_THRESHOLD:
            w = host_w // 2
        else:
            w = host_w * 2 // 3
        w = max(self.MIN_WIDTH, min(w, host_w - self.HOST_MARGIN))
        if w < self.MIN_WIDTH and host_w > self.MIN_WIDTH:
            w = self.MIN_WIDTH
        return max(self.MIN_WIDTH, w) if host_w > self.MIN_WIDTH else max(0, w)

    def _apply_geometry(self):
        if self._host is None:
            return
        try:
            host_w = self._host.width()
            host_h = self._host.height()
        except RuntimeError:
            return
        if host_w <= 0 or host_h <= 0:
            return
        self.setGeometry(0, 0, host_w, host_h)
        self.scrim.setGeometry(0, 0, host_w, host_h)
        drawer_w = self._compute_width()
        self.panel.setGeometry(host_w - drawer_w, 0, drawer_w, host_h)

    def eventFilter(self, obj, event):
        if obj is self._host and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._apply_geometry)
        return super().eventFilter(obj, event)

    def _on_host_destroyed(self, *_args):
        self._host = None
        self._closed = True
        self._stop_animations()

    # ---------- public api ----------
    def show_drawer(self):
        if self._closed or self._host is None:
            return
        self._apply_geometry()
        self.setVisible(True)
        self.scrim.setVisible(True)
        self.panel.setVisible(True)
        self.panel.raise_()
        self.scrim.raise_()
        self.panel.raise_()
        self._run_enter_animation()

    def close_drawer(self):
        if self._closing or self._closed:
            return
        self._closing = True
        self._stop_animations()
        self._run_exit_animation()

    # ---------- animations ----------
    @staticmethod
    def _safe_stop(obj):
        if obj is None:
            return
        try:
            import sip
            if sip.isdeleted(obj):
                return
        except ImportError:
            pass
        try:
            obj.stop()
        except RuntimeError:
            pass

    def _stop_animations(self):
        group = self._anim_group
        self._anim_group = None
        if group is not None:
            self._safe_stop(group)
            try:
                group.deleteLater()
            except RuntimeError:
                pass

    def _run_parallel(self, anims, on_finished=None):
        self._stop_animations()
        group = QParallelAnimationGroup(self)
        for anim in anims:
            group.addAnimation(anim)
        self._anim_group = group
        if on_finished is not None:
            group.finished.connect(on_finished)
        group.start()

    def _run_enter_animation(self):
        host_w = self._host.width()
        drawer_w = self._compute_width()
        start_pos = QPoint(host_w, 0)
        end_pos = QPoint(host_w - drawer_w, 0)

        self.panel.move(start_pos)
        self.panel.setWindowOpacity(0.0)
        self.scrim.setWindowOpacity(0.0)

        pos = QPropertyAnimation(self.panel, b"pos", self)
        pos.setDuration(self.DURATION_ENTER)
        pos.setEasingCurve(QEasingCurve.Type.OutCubic)
        pos.setStartValue(start_pos)
        pos.setEndValue(end_pos)

        panel_opacity = QPropertyAnimation(self.panel, b"windowOpacity", self)
        panel_opacity.setDuration(self.DURATION_ENTER)
        panel_opacity.setEasingCurve(QEasingCurve.Type.OutCubic)
        panel_opacity.setStartValue(0.0)
        panel_opacity.setEndValue(1.0)

        scrim_opacity = QPropertyAnimation(self.scrim, b"windowOpacity", self)
        scrim_opacity.setDuration(self.DURATION_ENTER)
        scrim_opacity.setEasingCurve(QEasingCurve.Type.OutCubic)
        scrim_opacity.setStartValue(0.0)
        scrim_opacity.setEndValue(1.0)

        self._run_parallel([pos, panel_opacity, scrim_opacity])

    def _run_exit_animation(self):
        if self._host is None:
            self._finish_close()
            return
        host_w = self._host.width()
        start_pos = self.panel.pos()
        end_pos = QPoint(host_w, 0)

        pos = QPropertyAnimation(self.panel, b"pos", self)
        pos.setDuration(self.DURATION_EXIT)
        pos.setEasingCurve(QEasingCurve.Type.InCubic)
        pos.setStartValue(start_pos)
        pos.setEndValue(end_pos)

        panel_opacity = QPropertyAnimation(self.panel, b"windowOpacity", self)
        panel_opacity.setDuration(self.DURATION_EXIT)
        panel_opacity.setEasingCurve(QEasingCurve.Type.InCubic)
        panel_opacity.setStartValue(max(0.0, float(self.panel.windowOpacity())))
        panel_opacity.setEndValue(0.0)

        scrim_opacity = QPropertyAnimation(self.scrim, b"windowOpacity", self)
        scrim_opacity.setDuration(self.DURATION_EXIT)
        scrim_opacity.setEasingCurve(QEasingCurve.Type.InCubic)
        scrim_opacity.setStartValue(max(0.0, float(self.scrim.windowOpacity())))
        scrim_opacity.setEndValue(0.0)

        self._run_parallel([pos, panel_opacity, scrim_opacity], on_finished=self._finish_close)

    def _finish_close(self):
        self._stop_animations()
        self._closed = True
        try:
            self.scrim.hide()
            self.panel.hide()
            self.hide()
        except RuntimeError:
            pass
        host = self._host
        if host is not None:
            try:
                host.removeEventFilter(self)
            except RuntimeError:
                pass
        self._host = None
        self.deleteLater()
