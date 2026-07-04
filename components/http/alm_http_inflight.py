"""ALM HTTP 进行中计数：供在线/离线标签旁活动小点展示。"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

from PyQt6.QtCore import QCoreApplication, QObject, pyqtSignal

_lock = threading.Lock()
_active_count = 0
_active_kinds: dict[str, int] = {}


class AlmHttpInflightNotifier(QObject):
    activity_changed = pyqtSignal()

    _instance: AlmHttpInflightNotifier | None = None

    @classmethod
    def instance(cls) -> AlmHttpInflightNotifier:
        if cls._instance is None:
            app = QCoreApplication.instance()
            parent = app if isinstance(app, QObject) else None
            cls._instance = AlmHttpInflightNotifier(parent)
        return cls._instance


def alm_http_inflight_count() -> int:
    with _lock:
        return _active_count


def alm_http_inflight_kinds() -> dict[str, int]:
    with _lock:
        return dict(_active_kinds)


def _notify_activity_changed() -> None:
    try:
        AlmHttpInflightNotifier.instance().activity_changed.emit()
    except RuntimeError:
        pass


def alm_http_request_begin(kind: str = "http") -> None:
    global _active_count
    token = str(kind or "http").strip() or "http"
    with _lock:
        _active_count += 1
        _active_kinds[token] = _active_kinds.get(token, 0) + 1
    _notify_activity_changed()


def alm_http_request_end(kind: str = "http") -> None:
    global _active_count
    token = str(kind or "http").strip() or "http"
    with _lock:
        if _active_count > 0:
            _active_count -= 1
        current = _active_kinds.get(token, 0)
        if current <= 1:
            _active_kinds.pop(token, None)
        else:
            _active_kinds[token] = current - 1
    _notify_activity_changed()


@contextmanager
def alm_http_request_scope(kind: str = "http") -> Iterator[None]:
    alm_http_request_begin(kind)
    try:
        yield
    finally:
        alm_http_request_end(kind)
