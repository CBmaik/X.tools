"""发布列 UI 帧预算调度：debounce 到期后分批刷新，避免单帧主线程卡顿。"""

from __future__ import annotations

from PyQt6.QtCore import QObject, QTimer

from utils.runtime_tuning import publish_display_max_keys_per_frame


class PublishDisplayScheduler(QObject):
    """16ms 帧 tick，每帧最多处理 N 个 publish key。"""

    FRAME_MS = 16

    def __init__(self, bridge, parent=None) -> None:
        super().__init__(parent or bridge)
        self._bridge = bridge
        self._pending_keys: list[str] = []
        self._pending_set: set[str] = set()
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(self.FRAME_MS)
        self._frame_timer.timeout.connect(self._process_frame)

    def enqueue_keys(self, keys: list[str]) -> None:
        if not keys:
            return
        added = False
        for key in keys:
            sk = str(key)
            if not sk or sk in self._pending_set:
                continue
            self._pending_set.add(sk)
            self._pending_keys.append(sk)
            added = True
        if added and not self._frame_timer.isActive():
            self._frame_timer.start()

    def has_pending(self) -> bool:
        return bool(self._pending_keys)

    def drain_pending_keys(self) -> list[str]:
        keys = self._pending_keys[:]
        self.clear()
        return keys

    def clear(self) -> None:
        try:
            if self._frame_timer.isActive():
                self._frame_timer.stop()
        except RuntimeError:
            pass
        self._pending_keys.clear()
        self._pending_set.clear()

    def flush_all(self) -> None:
        """立即处理全部 pending keys（切回 active Tab 等场景）。"""
        if not self._pending_keys:
            return
        keys = self._pending_keys[:]
        self.clear()
        self._bridge._apply_ui_for_keys(keys)

    def _process_frame(self) -> None:
        if not self._pending_keys:
            self._frame_timer.stop()
            return
        if not getattr(self._bridge, "_ui_active", True):
            return

        max_keys = publish_display_max_keys_per_frame()
        if max_keys <= 0:
            batch = self._drain_all()
        else:
            batch = self._drain_n(max_keys)

        if batch:
            self._bridge._apply_ui_for_keys(batch)

        if not self._pending_keys:
            self._frame_timer.stop()

    def _drain_n(self, n: int) -> list[str]:
        batch = self._pending_keys[:n]
        del self._pending_keys[:n]
        for key in batch:
            self._pending_set.discard(key)
        return batch

    def _drain_all(self) -> list[str]:
        batch = self._pending_keys[:]
        self._pending_keys.clear()
        self._pending_set.clear()
        return batch
