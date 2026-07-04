"""
跨线程安全的页签日志变更通知（主线程 QObject + Queued 投递）。

供 TabLogsManager 在写入后 emit，LogEventManager 注册各页签刷新槽，实现事件驱动刷新；
与 LogUpdateManager 的低频 watchdog 定时器互补，形成闭环。

高频 burst 下可通过 LOG_REFRESH_COALESCE_MS 合帧，减少重复的 get_logs/筛选/UI 同步。
"""
from __future__ import annotations

from typing import Callable, Dict, Optional, Set

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication

from utils.qt_main_thread import is_main_thread

_bridge: Optional["LogRefreshBridge"] = None
_global_logs_sig_connected: bool = False
_page_refresh_slots: Dict[str, Callable[[], None]] = {}


class LogRefreshBridge(QObject):
    """页签标题变更信号（任意线程 emit → 槽在主线程执行）。"""

    logs_changed = pyqtSignal(str)
    # 从任意线程 emit，Queued 到主线程后再入 pending 并重启合帧定时器（避免工作线程直接 QTimer.start）
    _tab_dirty = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pending_tabs: Set[str] = set()
        self._coalesce_timer = QTimer(self)
        self._coalesce_timer.setSingleShot(True)
        self._coalesce_timer.timeout.connect(self._flush_coalesced_pending)
        self._tab_dirty.connect(self._on_tab_dirty_main_thread, Qt.ConnectionType.QueuedConnection)

    def _flush_coalesced_pending(self) -> None:
        batch = self._pending_tabs
        self._pending_tabs = set()
        for tab_title in batch:
            _dispatch_log_refresh_impl(tab_title)

    def _on_tab_dirty_main_thread(self, tab_title: str) -> None:
        from utils.log.log_burst_controller import LogBurstController

        if not tab_title:
            return
        self._pending_tabs.add(tab_title)
        ms = LogBurstController.refresh_coalesce_ms(tab_title)
        self._coalesce_timer.start(ms)

    def schedule_tab_refresh(self, tab_title: str) -> None:
        """合帧或立即投递 tab 刷新（可从任意线程调用）。"""
        from utils.log.config import config

        ms = int(getattr(config, "LOG_REFRESH_COALESCE_MS", 0) or 0)
        if ms <= 0:
            try:
                self._tab_dirty.emit(tab_title)
            except Exception:
                pass
            return
        try:
            self._tab_dirty.emit(tab_title)
        except Exception:
            pass


def ensure_log_refresh_bridge(parent: QObject) -> LogRefreshBridge:
    """确保桥接对象存在；优先挂在 QApplication 上，避免随单个 log_container 销毁而失效。"""
    global _bridge
    if _bridge is None:
        app = QApplication.instance()
        _bridge = LogRefreshBridge(app if app is not None else parent)
    return _bridge


def _dispatch_log_refresh_impl(tab_title: str) -> None:
    fn = _page_refresh_slots.get(tab_title)
    if fn is not None:
        try:
            fn()
        except Exception:
            pass


def emit_log_tab_changed(tab_title: str) -> None:
    """在日志数据变更后调用（可从工作线程调用）。"""
    if not tab_title:
        return
    b = _bridge
    if b is None:
        return
    try:
        b.schedule_tab_refresh(tab_title)
    except Exception:
        pass


def register_log_page_refresh(tab_title: str, fn: Callable[[], None]) -> None:
    _page_refresh_slots[tab_title] = fn


def unregister_log_page_refresh(tab_title: str) -> None:
    _page_refresh_slots.pop(tab_title, None)


def dispatch_log_refresh(tab_title: str) -> None:
    """立即刷新指定页签（合帧 flush / 信号槽 / 测试直接调用）。"""
    if not tab_title:
        return
    if not is_main_thread():
        b = _bridge
        if b is not None:
            try:
                b._tab_dirty.emit(tab_title)
            except Exception:
                pass
        return
    _dispatch_log_refresh_impl(tab_title)


def mark_global_bridge_connected() -> None:
    global _global_logs_sig_connected
    _global_logs_sig_connected = True


def is_global_bridge_connected() -> bool:
    return _global_logs_sig_connected
