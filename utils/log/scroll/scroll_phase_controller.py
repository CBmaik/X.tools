"""滚动阶段控制器：滚动中降级几何，静止后触发精测。"""

from PyQt6.QtCore import QTimer


class ScrollPhaseController:
    """valueChanged 活跃期标记 Scrolling；idle_ms 无活动后回调 on_idle。"""

    def __init__(self, idle_ms=150, on_idle=None, parent=None):
        self._idle_ms = max(0, int(idle_ms))
        self._on_idle = on_idle
        self._is_scrolling = False
        self._timer = QTimer(parent)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._handle_idle)

    @property
    def is_scrolling(self) -> bool:
        return self._is_scrolling

    def notify_scroll_activity(self) -> None:
        self._is_scrolling = True
        self._timer.start(self._idle_ms)

    def _handle_idle(self) -> None:
        self._is_scrolling = False
        if self._on_idle:
            self._on_idle()

    def cancel(self) -> None:
        self._timer.stop()
        self._is_scrolling = False
