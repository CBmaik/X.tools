"""热路径日志节流：减少 Worker 线程上的磁盘 I/O 与字符串分配。"""

from __future__ import annotations

import threading
import time
from typing import Callable


class ThrottledLogger:
    """按 key 节流同一 logger 调用（线程安全）。"""

    __slots__ = ("_times", "_lock", "_default_interval")

    def __init__(self, default_interval_sec: float = 10.0):
        self._times: dict[str, float] = {}
        self._lock = threading.Lock()
        self._default_interval = max(0.5, float(default_interval_sec))

    def should_log(self, key: str, interval_sec: float | None = None) -> bool:
        interval = self._default_interval if interval_sec is None else max(0.5, interval_sec)
        now = time.time()
        with self._lock:
            last = self._times.get(key, 0.0)
            if now - last < interval:
                return False
            self._times[key] = now
            if len(self._times) > 512:
                cutoff = now - interval * 4
                stale = [k for k, t in self._times.items() if t < cutoff]
                for k in stale[:256]:
                    self._times.pop(k, None)
            return True

    def log_if_allowed(
        self,
        key: str,
        log_fn: Callable[[], None],
        *,
        interval_sec: float | None = None,
    ) -> bool:
        if self.should_log(key, interval_sec):
            log_fn()
            return True
        return False
