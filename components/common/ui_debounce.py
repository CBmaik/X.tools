from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QObject, QTimer


class UiDebounceTimer:
    """单次触发的 UI 防抖定时器（与 draggable_list_base 模式一致）。"""

    def __init__(
        self,
        parent: QObject,
        callback: Callable[[], None],
        *,
        delay_ms: int = 100,
    ) -> None:
        self._timer = QTimer(parent)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(callback)
        self._delay_ms = max(0, int(delay_ms))

    def schedule(self, delay_ms: int | None = None) -> None:
        self._timer.start(self._delay_ms if delay_ms is None else max(0, int(delay_ms)))

    def cancel(self) -> None:
        self._timer.stop()

    def is_active(self) -> bool:
        return self._timer.isActive()
