"""Optional timing marks for PointsTable open/render paths.

Enable with environment variable: XTOOLS_TABLE_PERF=1
Logs at DEBUG level via global_logger.
"""
from __future__ import annotations

import os
from typing import Optional

from PyQt6.QtCore import QElapsedTimer


def is_table_perf_enabled() -> bool:
    v = os.environ.get("XTOOLS_TABLE_PERF", "").strip().lower()
    return v in ("1", "true", "yes", "on")


class TablePerfSession:
    """Cumulative marks from a zeroed QElapsedTimer (elapsed() in ms)."""

    def __init__(self, name: str, *, file_name: str = "", total_rows: int = 0):
        self._enabled = is_table_perf_enabled()
        self._name = name
        self._file_name = file_name
        self._total_rows = total_rows
        self._t: Optional[QElapsedTimer] = None
        self._last_ms = 0
        if self._enabled:
            self._t = QElapsedTimer()
            self._t.start()
            from utils.logger import global_logger

            global_logger.debug(
                f"[TABLE_PERF] begin {self._name} file={self._file_name!r} rows={self._total_rows}"
            )

    def mark(self, label: str) -> None:
        if not self._enabled or self._t is None:
            return
        now = int(self._t.elapsed())
        delta = now - self._last_ms
        self._last_ms = now
        from utils.logger import global_logger

        global_logger.debug(
            f"[TABLE_PERF] {self._name} +{delta}ms (segment) total={now}ms :: {label}"
        )

    def end(self, label: str = "end") -> None:
        if not self._enabled or self._t is None:
            return
        total = int(self._t.elapsed())
        from utils.logger import global_logger

        global_logger.debug(
            f"[TABLE_PERF] {self._name} total={total}ms :: {label}"
        )


def log_elapsed(timer: QElapsedTimer, label: str, *, file_name: str = "") -> None:
    if not is_table_perf_enabled():
        return
    ms = int(timer.elapsed())
    from utils.logger import global_logger

    suffix = f" file={file_name!r}" if file_name else ""
    global_logger.debug(f"[TABLE_PERF] {label}{suffix} {ms}ms")
