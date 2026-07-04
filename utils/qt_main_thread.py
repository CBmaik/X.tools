"""将 callable 安全投递到 Qt GUI 主线程执行。"""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QObject, Qt, QThread, pyqtSignal


class MainThreadDispatcher(QObject):
    """在 QApplication 主线程创建；可从任意线程 emit call 信号。"""

    call = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.call.connect(self._dispatch, Qt.ConnectionType.QueuedConnection)

    @staticmethod
    def _dispatch(fn):
        if callable(fn):
            fn()


_dispatcher: MainThreadDispatcher | None = None


def ensure_main_thread_dispatcher(parent=None) -> MainThreadDispatcher | None:
    global _dispatcher
    if _dispatcher is not None:
        return _dispatcher
    try:
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return None
        _dispatcher = MainThreadDispatcher(parent or app)
        if QThread.currentThread() != app.thread():
            _dispatcher.moveToThread(app.thread())
        return _dispatcher
    except Exception:
        return None


def is_main_thread() -> bool:
    try:
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return True
        return QThread.currentThread() == app.thread()
    except Exception:
        return True


def run_on_main_thread(fn: Callable[[], None]) -> None:
    if fn is None or not callable(fn):
        return
    if is_main_thread():
        fn()
        return
    dispatcher = ensure_main_thread_dispatcher()
    if dispatcher is None:
        return
    dispatcher.call.emit(fn)


def defer_on_main_thread(fn: Callable[[], None]) -> None:
    """下一事件循环在主线程执行（可从任意线程安全调用）。"""
    if fn is None or not callable(fn):
        return

    def _defer_once() -> None:
        from PyQt6.QtCore import QTimer

        QTimer.singleShot(0, fn)

    if is_main_thread():
        _defer_once()
        return
    dispatcher = ensure_main_thread_dispatcher()
    if dispatcher is None:
        return
    dispatcher.call.emit(_defer_once)
