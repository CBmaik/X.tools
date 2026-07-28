"""ALM 后台调度：守护线程检测截止 + 主线程调度桥投递。

托盘下 Queued 槽与 QTimer.singleShot 常不执行；Windows 用 PostMessage / SetTimer 唤醒，
在 native 过滤器内同步执行轮询。轮询唤醒与会话监视采用相同双通道（PostMessage + signal）。
"""
from __future__ import annotations

import sys
import threading
import time

from PyQt6.QtCore import (
    QAbstractEventDispatcher,
    QAbstractNativeEventFilter,
    QCoreApplication,
    QObject,
    QThread,
    pyqtSignal,
    pyqtSlot,
)

from components.alm.support.alm_logger import global_logger

WM_TIMER = 0x0113
ALM_POLL_TIMER_ID = 0x5A11
WM_ALM_POLL_WAKE = 0x8000 + 0x1A2
WM_ALM_SESSION_WAKE = 0x8000 + 0x1A3

# region agent log
_AGENT_DEBUG_LOG = r"C:\Users\dychenb\Desktop\X.tools\debug-e59ccd.log"
_qt_setparent_trap_installed = False


def _agent_dbg(hypothesis_id: str, location: str, message: str, data: dict | None = None) -> None:
    try:
        import json

        payload = {
            "sessionId": "e59ccd",
            "runId": "post-fix",
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data or {},
            "timestamp": int(time.time() * 1000),
        }
        with open(_AGENT_DEBUG_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _install_setparent_qt_trap() -> None:
    global _qt_setparent_trap_installed
    if _qt_setparent_trap_installed:
        return
    try:
        import traceback

        from PyQt6.QtCore import qInstallMessageHandler

        prev_handler = None

        def _handler(mode, context, message):  # noqa: ANN001
            text = str(message or "")
            if "Cannot set parent" in text or "different thread" in text:
                _agent_dbg(
                    "A",
                    "qt_message_handler",
                    text,
                    {
                        "thread": threading.current_thread().name,
                        "tid": threading.get_ident(),
                        "file": getattr(context, "file", None),
                        "line": getattr(context, "line", None),
                        "stack": "".join(traceback.format_stack(limit=30)),
                    },
                )
            if prev_handler is not None:
                try:
                    prev_handler(mode, context, message)
                except Exception:
                    pass

        prev_handler = qInstallMessageHandler(_handler)
        _qt_setparent_trap_installed = True
        _agent_dbg(
            "A",
            "qt_message_handler",
            "setParent trap installed",
            {"thread": threading.current_thread().name, "tid": threading.get_ident()},
        )
    except Exception as exc:
        _agent_dbg("A", "qt_message_handler", f"trap install failed: {exc}", {})


# endregion


def _windows_msg_id_at(address: int) -> int | None:
    try:
        import ctypes

        if address <= 0:
            return None
        offset = ctypes.sizeof(ctypes.c_void_p)
        return int(ctypes.c_uint.from_address(address + offset).value)
    except Exception:
        return None


def _windows_msg_wparam_at(address: int) -> int | None:
    try:
        import ctypes

        if address <= 0:
            return None
        offset = ctypes.sizeof(ctypes.c_void_p) + ctypes.sizeof(ctypes.c_uint)
        return int(ctypes.c_size_t.from_address(address + offset).value)
    except Exception:
        return None


class _AlmWindowsTimerNativeFilter(QAbstractNativeEventFilter):
    """在 GUI 线程同步处理唤醒消息（不吞消息、不用 singleShot）。"""

    def __init__(self, scheduler: AlmBackgroundScheduler) -> None:
        super().__init__()
        self._scheduler = scheduler

    def nativeEventFilter(self, eventType, message):  # noqa: N802
        self._scheduler._handle_windows_native_message(eventType, message)
        return False, 0


class AlmMainThreadDispatch(QObject):
    """主线程执行轮询/会话监视槽。"""

    def __init__(self, host: QObject, parent: QObject | None = None) -> None:
        super().__init__(parent or host)
        self._host = host

    @pyqtSlot(str)
    def dispatch_poll(self, source: str) -> None:
        slot = getattr(self._host, "_on_alm_scheduled_poll_due", None)
        if callable(slot):
            slot(source)

    @pyqtSlot(str)
    def dispatch_session_watch(self, source: str) -> None:
        slot = getattr(self._host, "_on_alm_session_watch_due", None)
        if callable(slot):
            slot(source)


class AlmBackgroundScheduler(QObject):
    _MIN_WAKE_SEC = 5.0

    poll_wake_requested = pyqtSignal(str)
    session_wake_requested = pyqtSignal(str)
    tray_poll_finished = pyqtSignal(object)

    def __init__(
        self,
        *,
        poll_interval_ms: int,
        session_watch_interval_ms: int,
        host: QObject | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._host = host
        self._dispatch: AlmMainThreadDispatch | None = None
        if host is not None:
            self._dispatch = AlmMainThreadDispatch(host, parent=host)
        self._poll_interval_sec = max(1.0, poll_interval_ms / 1000.0)
        self._watch_interval_sec = max(1.0, session_watch_interval_ms / 1000.0)
        self._wake_sec = min(
            self._MIN_WAKE_SEC,
            self._poll_interval_sec,
            self._watch_interval_sec,
        )
        self._lock = threading.Lock()
        now = time.monotonic()
        self._poll_due_mono = now + self._poll_interval_sec
        self._watch_due_mono = now + self._watch_interval_sec
        self._last_poll_attempt_mono: float | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._win_timer_armed = False
        self._win_poll_timer_hwnd = 0
        self._win_timer_period_ms = 0
        self._win_timer_proc_ref = None
        self._win_timer_filter: _AlmWindowsTimerNativeFilter | None = None
        self._tray_poll_lock = threading.Lock()
        self._tray_poll_active = False
        # Win32 hwnd 缓存：仅 GUI 线程可刷新；唤醒线程只读缓存。
        # 禁止对 ALM host（工作区）调用 winId()：会强制原生窗口并破坏列表滚动。
        self._cached_message_hwnd = 0
        self.poll_wake_requested.connect(self._execute_poll_if_overdue)
        self.session_wake_requested.connect(self._execute_session_watch)

    @property
    def poll_interval_sec(self) -> float:
        return self._poll_interval_sec

    def seconds_until_poll(self) -> float:
        with self._lock:
            return max(0.0, self._poll_due_mono - time.monotonic())

    def poll_is_overdue(self) -> bool:
        return self.seconds_until_poll() <= 0.0

    @property
    def last_poll_attempt_mono(self) -> float | None:
        return self._last_poll_attempt_mono

    def mark_poll_attempt_started(self) -> float:
        """记录一次轮询尝试开始（主线程/托盘线程共用，并同步到 MainWindow）。"""
        now = time.monotonic()
        with self._lock:
            self._poll_due_mono = now + self._poll_interval_sec
            self._last_poll_attempt_mono = now
        self._sync_poll_attempt_to_host(now)
        app = QCoreApplication.instance()
        if (
            self._host_is_tray_hidden()
            and app is not None
            and QThread.currentThread() is app.thread()
        ):
            self.reschedule_windows_poll_timer()
        return now

    def _sync_poll_attempt_to_host(self, at_mono: float) -> None:
        host = self._host
        if host is None:
            return
        try:
            host._alm_last_poll_attempt_mono = at_mono
        except Exception:
            pass

    def align_poll_after_manual_run(self) -> None:
        self.mark_poll_attempt_started()

    def on_tray_hidden(self) -> None:
        """进托盘：确保原生消息 hwnd 并按剩余间隔装配 SetTimer。"""
        self._refresh_hwnd_cache()
        self.reschedule_windows_poll_timer()
        if self.poll_is_overdue():
            self._maybe_run_tray_poll_worker("tray-hide")

    def _host_is_tray_hidden(self) -> bool:
        host = self._host
        if host is None:
            return False
        try:
            return not bool(host.isVisible())
        except Exception:
            return False

    def _handle_windows_native_message(self, eventType: object, message: object) -> None:
        if sys.platform != "win32" or eventType != b"windows_generic_MSG":
            return
        addr = int(message)
        msg_id = _windows_msg_id_at(addr)
        if msg_id == WM_ALM_POLL_WAKE:
            self._execute_poll_if_overdue("win-msg")
            return
        if msg_id == WM_ALM_SESSION_WAKE:
            self._execute_session_watch("win-msg")
            return
        if msg_id == WM_TIMER:
            wparam = _windows_msg_wparam_at(addr)
            if wparam is not None and (int(wparam) & 0xFFFF) == ALM_POLL_TIMER_ID:
                self._execute_poll_if_overdue("win-timer")
                self.reschedule_windows_poll_timer()

    def _is_gui_thread(self) -> bool:
        app = QCoreApplication.instance()
        if app is None:
            return False
        return QThread.currentThread() is app.thread()

    def _resolve_message_hwnd_gui(self) -> int:
        """仅使用独立消息锚点 hwnd，绝不对 ALM host 调用 winId()。"""
        host = self._host
        if host is None:
            return 0
        anchor = getattr(host, "_alm_poll_message_anchor", None)
        if anchor is None:
            return 0
        try:
            ensure = getattr(anchor, "ensure_shown", None)
            if callable(ensure):
                hwnd = int(ensure())
            elif sys.platform != "win32":
                # 非 Windows：锚点是独立 Tool 窗口，可安全 winId
                hwnd = int(anchor.winId())
            else:
                hwnd = 0
            return hwnd if hwnd > 0 else 0
        except Exception:
            return 0

    def _refresh_hwnd_cache(self) -> None:
        """仅 GUI 线程：创建/刷新 PostMessage 用的消息锚点 hwnd 缓存。"""
        if not self._is_gui_thread():
            # region agent log
            _agent_dbg(
                "B",
                "alm_background_scheduler._refresh_hwnd_cache",
                "skipped refresh off GUI thread",
                {
                    "thread": threading.current_thread().name,
                    "tid": threading.get_ident(),
                    "cached_message": self._cached_message_hwnd,
                },
            )
            # endregion
            return
        msg = self._resolve_message_hwnd_gui()
        self._cached_message_hwnd = msg if msg > 0 else 0
        # region agent log
        _agent_dbg(
            "S",
            "alm_background_scheduler._refresh_hwnd_cache",
            "hwnd cache refreshed (message anchor only; host.winId skipped)",
            {
                "thread": threading.current_thread().name,
                "cached_message": self._cached_message_hwnd,
                "host_winid_called": False,
            },
        )
        # endregion

    def _message_hwnd(self) -> int:
        if self._is_gui_thread():
            hwnd = self._resolve_message_hwnd_gui()
            if hwnd > 0:
                self._cached_message_hwnd = hwnd
            return hwnd if hwnd > 0 else 0
        # region agent log
        _agent_dbg(
            "B",
            "alm_background_scheduler._message_hwnd",
            "using cached message hwnd (non-GUI)",
            {
                "thread": threading.current_thread().name,
                "tid": threading.get_ident(),
                "cached_message": self._cached_message_hwnd,
            },
        )
        # endregion
        return int(self._cached_message_hwnd or 0)

    def _gui_thread_id(self) -> int:
        if sys.platform != "win32":
            return 0
        hwnd = self._message_hwnd()
        if hwnd <= 0:
            return 0
        try:
            import ctypes

            tid = ctypes.c_ulong(0)
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(tid))
            return int(tid.value)
        except Exception:
            return 0

    def _post_windows_message(self, hwnd: int, msg_id: int) -> None:
        if sys.platform != "win32" or hwnd <= 0:
            return
        try:
            import ctypes

            user32 = ctypes.windll.user32
            if not user32.IsWindow(hwnd):
                global_logger.warning("[ALM] scheduler IsWindow=false hwnd=%s", hwnd)
                return
            if not user32.PostMessageW(hwnd, msg_id, 0, 0):
                err = ctypes.windll.kernel32.GetLastError()
                global_logger.warning(
                    "[ALM] scheduler PostMessage(0x%x) hwnd=%s err=%s",
                    msg_id,
                    hwnd,
                    err,
                )
        except Exception as exc:
            global_logger.warning("[ALM] scheduler PostMessage(0x%x) failed: %s", msg_id, exc)

    def _post_poll_wake(self) -> None:
        # 只投递到独立消息锚点，不对 ALM 工作区 host 做 PostMessage/winId
        hwnd = self._message_hwnd()
        self._post_windows_message(hwnd, WM_ALM_POLL_WAKE)

    def _post_session_wake(self) -> None:
        hwnd = self._message_hwnd()
        self._post_windows_message(hwnd, WM_ALM_SESSION_WAKE)

    @pyqtSlot(str)
    def _execute_poll_if_overdue(self, source: str) -> None:
        if self._dispatch is None:
            return
        if not self.poll_is_overdue():
            global_logger.debug(
                "[ALM] poll wake ignored (%s): next in %.1fs",
                source,
                self.seconds_until_poll(),
            )
            return
        global_logger.debug("[ALM] poll wake due (%s)", source)
        if self._host_is_tray_hidden():
            self._maybe_run_tray_poll_worker(source)
            return
        self._dispatch.dispatch_poll(source)

    @pyqtSlot(str)
    def _execute_session_watch(self, source: str) -> None:
        if self._dispatch is None:
            return
        self._dispatch.dispatch_session_watch(source)

    def _install_windows_timer_filter(self) -> None:
        if sys.platform != "win32" or self._win_timer_filter is not None:
            return
        if not self._is_gui_thread():
            # region agent log
            _agent_dbg(
                "C",
                "alm_background_scheduler._install_windows_timer_filter",
                "skipped filter install off GUI thread",
                {"thread": threading.current_thread().name, "tid": threading.get_ident()},
            )
            # endregion
            return
        app = QCoreApplication.instance()
        if app is None:
            return
        self._win_timer_filter = _AlmWindowsTimerNativeFilter(self)
        app.installNativeEventFilter(self._win_timer_filter)

    def _ensure_win_timer_proc(self):
        if self._win_timer_proc_ref is not None:
            return self._win_timer_proc_ref
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32

            @ctypes.WINFUNCTYPE(
                None,
                wintypes.HWND,
                wintypes.UINT,
                ctypes.c_void_p,
                wintypes.DWORD,
            )
            def timer_proc(hwnd, _u_msg, timer_id, _dw_time) -> None:
                if int(timer_id or 0) & 0xFFFF != ALM_POLL_TIMER_ID:
                    return
                if hwnd and user32.IsWindow(hwnd):
                    user32.PostMessageW(int(hwnd), WM_ALM_POLL_WAKE, 0, 0)

            self._win_timer_proc_ref = timer_proc
            return timer_proc
        except Exception as exc:
            global_logger.warning("[ALM] scheduler timer proc error: %s", exc)
            return None

    def _maybe_run_tray_poll_worker(self, source: str) -> None:
        """托盘且 GUI 事件泵停滞时，在独立线程直接发 HTTP（不依赖主线程槽）。"""
        if not self._host_is_tray_hidden() or not self.poll_is_overdue():
            return
        with self._tray_poll_lock:
            if self._tray_poll_active:
                return
            self._tray_poll_active = True
        self.mark_poll_attempt_started()

        scheduler = self

        def work() -> None:
            try:
                from components.alm.http.alm_tray_poll import run_tray_scheduled_poll

                summary = run_tray_scheduled_poll(f"{source}-tray")
                if summary:
                    try:
                        scheduler.tray_poll_finished.emit(summary)
                    except RuntimeError:
                        pass
                    scheduler._pulse_main_event_loop()
                if scheduler._host_is_tray_hidden():
                    # 托盘 worker 仅用已缓存 hwnd 装配定时器，禁止在该线程 create/winId
                    scheduler.reschedule_windows_poll_timer()
            except Exception as exc:
                global_logger.warning("[ALM] tray poll worker failed: %s", exc)
            finally:
                with scheduler._tray_poll_lock:
                    scheduler._tray_poll_active = False

        threading.Thread(target=work, name="alm-tray-poll", daemon=True).start()

    def _uninstall_windows_timer_filter(self) -> None:
        filt = self._win_timer_filter
        if filt is None:
            return
        app = QCoreApplication.instance()
        if app is not None:
            app.removeNativeEventFilter(filt)
        self._win_timer_filter = None

    def reschedule_windows_poll_timer(self) -> None:
        """按距离下次轮询的剩余时间装配 SetTimer（到期后触发 win-timer 并再次装配）。"""
        if sys.platform != "win32":
            return
        if self._is_gui_thread():
            self._install_windows_timer_filter()
            hwnd = self._message_hwnd()
        else:
            # region agent log
            _agent_dbg(
                "C",
                "alm_background_scheduler.reschedule_windows_poll_timer",
                "reschedule off GUI thread using cache only",
                {
                    "thread": threading.current_thread().name,
                    "tid": threading.get_ident(),
                    "cached_message": self._cached_message_hwnd,
                },
            )
            # endregion
            hwnd = int(self._cached_message_hwnd or 0)
        if hwnd <= 0:
            return
        remaining_ms = max(1000, int(self.seconds_until_poll() * 1000))
        if (
            self._win_timer_armed
            and self._win_poll_timer_hwnd == hwnd
            and abs(self._win_timer_period_ms - remaining_ms) < 500
        ):
            return
        if self._win_poll_timer_hwnd > 0 and self._win_poll_timer_hwnd != hwnd:
            self._kill_windows_poll_timer()
        try:
            import ctypes

            user32 = ctypes.windll.user32
            user32.KillTimer(hwnd, ALM_POLL_TIMER_ID)
            timer_proc = self._ensure_win_timer_proc()
            timer_id = user32.SetTimer(
                hwnd,
                ALM_POLL_TIMER_ID,
                remaining_ms,
                timer_proc,
            )
            if timer_id == 0:
                global_logger.warning("[ALM] scheduler SetTimer failed hwnd=%s", hwnd)
                self._win_timer_armed = False
                self._win_poll_timer_hwnd = 0
                self._win_timer_period_ms = 0
                return
            self._win_timer_armed = True
            self._win_poll_timer_hwnd = hwnd
            self._win_timer_period_ms = remaining_ms
            global_logger.info(
                "[ALM] scheduler SetTimer armed interval=%ss hwnd=%s",
                remaining_ms / 1000.0,
                hwnd,
            )
        except Exception as exc:
            global_logger.warning("[ALM] scheduler SetTimer error: %s", exc)
            self._win_timer_armed = False
            self._win_poll_timer_hwnd = 0
            self._win_timer_period_ms = 0

    def ensure_windows_poll_timer(self) -> None:
        """兼容旧调用：等同于 reschedule。"""
        self.reschedule_windows_poll_timer()

    def _kill_windows_poll_timer(self) -> None:
        if sys.platform != "win32":
            return
        hwnd = self._win_poll_timer_hwnd
        if hwnd <= 0:
            self._win_timer_armed = False
            self._win_timer_period_ms = 0
            return
        try:
            import ctypes

            ctypes.windll.user32.KillTimer(hwnd, ALM_POLL_TIMER_ID)
        except Exception:
            pass
        self._win_timer_armed = False
        self._win_poll_timer_hwnd = 0
        self._win_timer_period_ms = 0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        # region agent log
        _install_setparent_qt_trap()
        # endregion
        self._install_windows_timer_filter()
        # 必须在启动唤醒线程前于 GUI 线程缓存 hwnd，避免后续 winId() 跨线程
        self._refresh_hwnd_cache()
        # region agent log
        # 加速复现：约 12s 后触发首次到期唤醒（验证后移除）
        with self._lock:
            self._poll_due_mono = time.monotonic() + 12.0
        _agent_dbg(
            "E",
            "alm_background_scheduler.start",
            "scheduler started; first poll due forced ~12s for repro",
            {
                "thread": threading.current_thread().name,
                "cached_message": self._cached_message_hwnd,
            },
        )
        # endregion
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="alm-poll-wake",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._kill_windows_poll_timer()
        self._uninstall_windows_timer_filter()
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3.0)
        self._thread = None

    def request_poll_if_overdue(self, source: str) -> None:
        self._execute_poll_if_overdue(source)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            if self._stop_event.wait(timeout=self._wake_sec):
                break
            now = time.monotonic()
            poll_due = watch_due = False
            with self._lock:
                poll_due = now >= self._poll_due_mono
                if now >= self._watch_due_mono:
                    self._watch_due_mono = now + self._watch_interval_sec
                    watch_due = True
            if poll_due:
                if self._host_is_tray_hidden():
                    self._maybe_run_tray_poll_worker("wake-thread")
                else:
                    self._wake_main_for_poll("wake-thread")
            if watch_due:
                self._wake_main_for_session_watch("wake-thread")

    def _emit_poll_wake_signal(self, source: str) -> None:
        try:
            self.poll_wake_requested.emit(source)
        except RuntimeError:
            pass

    def _wake_main_for_poll(self, source: str) -> None:
        app = QCoreApplication.instance()
        if app is None or self._dispatch is None:
            return
        gui_thread = self._dispatch.thread()
        if gui_thread is not None and QThread.currentThread() is gui_thread:
            self._execute_poll_if_overdue(source)
            return
        # region agent log
        _agent_dbg(
            "A",
            "alm_background_scheduler._wake_main_for_poll",
            "wake from non-GUI thread",
            {
                "source": source,
                "thread": threading.current_thread().name,
                "tid": threading.get_ident(),
                "cached_message": self._cached_message_hwnd,
            },
        )
        # endregion
        if sys.platform == "win32":
            self._post_poll_wake()
        self._emit_poll_wake_signal(source)
        self._pulse_main_event_loop()

    def _wake_main_for_session_watch(self, source: str) -> None:
        app = QCoreApplication.instance()
        if app is None or self._dispatch is None:
            return
        gui_thread = self._dispatch.thread()
        if gui_thread is not None and QThread.currentThread() is gui_thread:
            self._execute_session_watch(source)
            return
        self._post_session_wake()
        try:
            self.session_wake_requested.emit(source)
        except RuntimeError:
            pass
        self._pulse_main_event_loop()

    def _pulse_main_event_loop(self) -> None:
        app = QCoreApplication.instance()
        if app is None:
            return
        dispatcher = QAbstractEventDispatcher.instance(app.thread())
        if dispatcher is not None:
            dispatcher.wakeUp()

    def _poke_gui_loop(self) -> None:
        if sys.platform == "win32":
            self._post_poll_wake()
        self._emit_poll_wake_signal("poke-gui")
        self._pulse_main_event_loop()
