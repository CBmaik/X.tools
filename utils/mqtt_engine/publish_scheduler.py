"""全局 MQTT 发布调度器：单 QTimer tick，合并多 Tab 周期定时任务。"""

from __future__ import annotations

import heapq
import threading
import time
from typing import Callable

from PyQt6.QtCore import QObject, QTimer

from utils.logger import global_logger as logger
from utils.mqtt_engine.performance_config import scheduler_purge_interval_ticks

_TICK_MS = 16


class MqttPublishScheduler(QObject):
    _instance = None
    _init_lock = threading.Lock()

    def __init__(self):
        super().__init__()
        self._heap: list = []
        self._seq = 0
        self._heap_lock = threading.Lock()
        self._entries: dict[str, dict] = {}
        self._tick_count = 0
        self._timer = QTimer(self)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._tick)

    @classmethod
    def instance(cls) -> "MqttPublishScheduler":
        if cls._instance is None:
            with cls._init_lock:
                if cls._instance is None:
                    cls._instance = MqttPublishScheduler()
                    cls._instance._timer.start()
        return cls._instance

    def schedule_once(self, owner_id: str, delay_ms: int, callback: Callable[[], None]) -> str:
        owner_id = str(owner_id or "default")
        handle = f"{owner_id}:once:{self._next_seq()}"
        fire_at = time.monotonic() * 1000.0 + max(0, int(delay_ms))
        with self._heap_lock:
            heapq.heappush(
                self._heap,
                (fire_at, self._seq, handle, "once", callback, None),
            )
            self._seq += 1
            self._entries[handle] = {"active": True, "owner_id": owner_id}
        return handle

    def schedule_recurring(
        self,
        owner_id: str,
        key: str,
        callback: Callable[[], None],
        get_delay_ms: Callable[[], int],
    ) -> str:
        owner_id = str(owner_id or "default")
        handle = f"{owner_id}:rec:{key}"
        self.cancel(handle)
        delay = max(100, int(get_delay_ms()))
        fire_at = time.monotonic() * 1000.0 + delay
        with self._heap_lock:
            heapq.heappush(
                self._heap,
                (fire_at, self._seq, handle, "recurring", callback, get_delay_ms),
            )
            self._seq += 1
            self._entries[handle] = {"active": True, "owner_id": owner_id}
        return handle

    def cancel(self, handle: str) -> None:
        with self._heap_lock:
            entry = self._entries.get(handle)
            if entry is not None:
                entry["active"] = False
                self._entries.pop(handle, None)

    def cancel_owner(self, owner_id: str) -> None:
        owner_id = str(owner_id or "")
        with self._heap_lock:
            for handle, entry in list(self._entries.items()):
                if entry.get("owner_id") == owner_id:
                    entry["active"] = False
                    self._entries.pop(handle, None)

    def has_active_owner(self, owner_id: str) -> bool:
        owner_id = str(owner_id or "")
        return any(
            entry.get("active") and entry.get("owner_id") == owner_id
            for entry in self._entries.values()
        )

    def purge_inactive_entries(self) -> int:
        """删除已取消或已触发的 once 条目，释放 callback 闭包引用。"""
        with self._heap_lock:
            stale = [
                handle
                for handle, entry in self._entries.items()
                if not entry.get("active")
            ]
            for handle in stale:
                self._entries.pop(handle, None)
            return len(stale)

    def entry_count(self) -> int:
        with self._heap_lock:
            return len(self._entries)

    def active_entry_count(self) -> int:
        with self._heap_lock:
            return sum(1 for entry in self._entries.values() if entry.get("active"))

    def _next_seq(self) -> int:
        with self._heap_lock:
            seq = self._seq
            self._seq += 1
            return seq

    def _remove_entry(self, handle: str) -> None:
        with self._heap_lock:
            self._entries.pop(handle, None)

    def _tick(self) -> None:
        now = time.monotonic() * 1000.0
        due = []
        with self._heap_lock:
            while self._heap and self._heap[0][0] <= now:
                due.append(heapq.heappop(self._heap))
        for _fire_at, _seq, handle, kind, callback, get_delay_ms in due:
            entry = self._entries.get(handle)
            if not entry or not entry.get("active"):
                self._remove_entry(handle)
                continue
            try:
                callback()
            except Exception as e:
                logger.error(f"PublishScheduler 回调失败: {handle}, {e}", exc_info=True)
            if kind == "once":
                self._remove_entry(handle)
                continue
            if kind == "recurring" and entry.get("active") and get_delay_ms:
                delay = max(100, int(get_delay_ms()))
                next_fire = time.monotonic() * 1000.0 + delay
                with self._heap_lock:
                    heapq.heappush(
                        self._heap,
                        (
                            next_fire,
                            self._seq,
                            handle,
                            "recurring",
                            callback,
                            get_delay_ms,
                        ),
                    )
                    self._seq += 1
            elif kind == "recurring":
                self._remove_entry(handle)

        self._tick_count += 1
        if self._tick_count % scheduler_purge_interval_ticks() == 0:
            self.purge_inactive_entries()


global_publish_scheduler = MqttPublishScheduler.instance()
