"""出站报文组装专用 Worker 池，与入站 GlobalMqttWorkerPool 隔离，避免 RX/TX build 互抢。"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor

from .performance_config import outbound_worker_max_threads


class GlobalOutboundBuildPool:
    _instance = None
    _init_lock = threading.Lock()

    def __init__(self, max_workers=None):
        if max_workers is None:
            configured = outbound_worker_max_threads()
            if configured > 0:
                max_workers = configured
            else:
                cpu = os.cpu_count() or 4
                max_workers = min(16, max(2, cpu))
        self._max_workers = max_workers
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="MQTT-OutBuild-",
        )
        self._pending = 0
        self._pending_lock = threading.Lock()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            with cls._init_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def submit(self, fn, *args, **kwargs):
        with self._pending_lock:
            self._pending += 1

        def _wrapped():
            try:
                return fn(*args, **kwargs)
            finally:
                with self._pending_lock:
                    self._pending -= 1

        return self._executor.submit(_wrapped)

    def get_status(self):
        with self._pending_lock:
            pending = self._pending
        return {
            "max_workers": self._max_workers,
            "pending_tasks": pending,
        }


global_outbound_build_pool = GlobalOutboundBuildPool.get_instance()
