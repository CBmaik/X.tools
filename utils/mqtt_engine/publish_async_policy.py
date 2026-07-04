"""Worker 线程异步 publish 策略：L1/L2/OutBuild 入队即返，不阻塞在 Paho。"""

from __future__ import annotations

import threading

from utils.logger import global_logger

from .performance_config import publish_async_worker_enabled

_OFFLOAD_PREFIXES = (
    "MQTT-Worker-",
    "MQTT-OutBuild-",
    "MQTT-IO-",
)

_main_thread_async_warned = False


def is_main_qt_thread() -> bool:
    """当前是否在 Qt GUI 主线程。"""
    try:
        from PyQt6.QtCore import QCoreApplication, QThread

        app = QCoreApplication.instance()
        if app is None:
            return False
        return QThread.currentThread() is app.thread()
    except Exception:
        return False


def is_offloaded_worker_thread() -> bool:
    """当前线程是否为应异步 publish 的后台 Worker（非 Publish 专用线程）。"""
    name = threading.current_thread().name
    if name.startswith("MQTT-Publish-"):
        return False
    for prefix in _OFFLOAD_PREFIXES:
        if name.startswith(prefix):
            return True
    lower = name.lower()
    if "threadpool" in lower:
        return True
    if name.startswith("Thread-") and "MQTT-Publish" not in name:
        return True
    return False


def should_publish_async(wait: bool | None) -> bool:
    """
    解析 mqtt_client_publish 的 wait 参数。

    wait=True  -> 同步等待 wire 完成（主线程会降级为 async）
    wait=False -> 异步入队即返
    wait=None  -> Worker 异步；主线程强制 async
    """
    global _main_thread_async_warned

    if is_main_qt_thread():
        if wait is True and not _main_thread_async_warned:
            _main_thread_async_warned = True
            global_logger.debug(
                "主线程 publish 已强制异步入队，忽略 wait=True"
            )
        return True

    if wait is not None:
        return not wait
    if not publish_async_worker_enabled():
        return False
    return is_offloaded_worker_thread()
