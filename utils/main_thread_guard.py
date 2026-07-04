"""主线程契约：禁止 GUI 线程执行阻塞 I/O，提供 DEBUG 断言与槽函数安全装饰器。"""

from __future__ import annotations

import functools
import os
import threading
import traceback
from typing import Callable, TypeVar

from utils.logger import global_logger
from utils.qt_main_thread import is_main_thread

F = TypeVar("F", bound=Callable)


def is_guard_enabled() -> bool:
    """DEBUG 模式下启用主线程阻塞检测。"""
    return os.environ.get("APP_DEBUG_MODE", "0") == "1"


def is_strict_guard() -> bool:
    """严格模式：主线程调用阻塞 API 时抛出 AssertionError。"""
    flag = os.environ.get("APP_MAIN_THREAD_STRICT", "0").strip().lower()
    return flag in ("1", "true", "yes", "on")


def assert_not_main_thread(operation: str = "blocking I/O") -> None:
    """在阻塞 API 入口调用；DEBUG 下记录或抛出违规。"""
    if not is_main_thread() or not is_guard_enabled():
        return
    msg = f"主线程禁止执行阻塞操作: {operation}"
    if is_strict_guard():
        raise AssertionError(msg)
    global_logger.warning(msg)


def next_request_id() -> int:
    """生成单调递增的请求代际 token。"""
    if not hasattr(next_request_id, "_counter"):
        next_request_id._counter = 0  # type: ignore[attr-defined]
    next_request_id._counter += 1  # type: ignore[attr-defined]
    return next_request_id._counter  # type: ignore[attr-defined]


def is_request_stale(expected_id: int, current_id: int) -> bool:
    return expected_id != current_id


def safe_slot(show_user_message: bool = True) -> Callable[[F], F]:
    """槽函数装饰器：捕获异常并记录，避免 silent failure。"""

    def decorator(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                global_logger.exception(f"槽函数 {fn.__qualname__} 异常: {exc}")
                if show_user_message:
                    try:
                        from utils.qt_main_thread import defer_on_main_thread

                        def _notify() -> None:
                            try:
                                from utils.app_tooltip import notify_error

                                notify_error(f"操作失败: {exc}")
                            except Exception:
                                pass

                        defer_on_main_thread(_notify)
                    except Exception:
                        pass
                return None

        return wrapper  # type: ignore[return-value]

    return decorator


def install_threading_excepthook() -> None:
    """安装后台线程未捕获异常钩子（Python 3.8+）。"""
    if getattr(install_threading_excepthook, "_installed", False):
        return

    def _hook(args: threading.ExceptHookArgs) -> None:
        exc_type = args.exc_type
        exc_value = args.exc_value
        exc_traceback = args.exc_traceback
        thread_name = args.thread.name if args.thread else "unknown"
        stack = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        global_logger.critical(
            f"后台线程未捕获异常 [{thread_name}]: {exc_type.__name__}: {exc_value}\n{stack}"
        )
        try:
            from utils.qt_main_thread import defer_on_main_thread

            msg = f"{exc_type.__name__}: {exc_value}"

            def _notify() -> None:
                try:
                    from utils.app_tooltip import notify_error

                    notify_error(f"后台任务异常: {msg}")
                except Exception:
                    pass

            defer_on_main_thread(_notify)
        except Exception:
            pass

    if hasattr(threading, "excepthook"):
        threading.excepthook = _hook
        install_threading_excepthook._installed = True  # type: ignore[attr-defined]
        global_logger.debug("threading.excepthook 已安装")
