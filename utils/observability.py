"""运行时可观测性：告警上下文、主窗口注册、DEBUG 主线程卡顿探测。"""

from __future__ import annotations

import os
import time
import weakref
from dataclasses import dataclass, field
from typing import Any, Optional

from utils.logger import global_logger

_MAIN_WINDOW_REF: weakref.ref | None = None
_WATCHDOG_INSTALLED = False
_LIGHT_CTX_CACHE: RuntimeContext | None = None
_LIGHT_CTX_CACHE_AT: float = 0.0
_LIGHT_CTX_CACHE_TTL_SEC = 0.1


def is_debug_mode() -> bool:
    return os.environ.get("APP_DEBUG_MODE", "0") == "1"


def is_main_thread_profiling_enabled() -> bool:
    if not is_debug_mode():
        return False
    flag = os.environ.get("APP_MAIN_THREAD_PROFILE", "1").strip().lower()
    return flag in ("1", "true", "yes", "on")


def is_production_watchdog_enabled() -> bool:
    flag = os.environ.get("APP_MAIN_THREAD_WATCHDOG", "1").strip().lower()
    return flag in ("1", "true", "yes", "on")


def register_main_window(window) -> None:
    """注册主窗口弱引用，供后台线程安全读取 UI 上下文。"""
    global _MAIN_WINDOW_REF, _LIGHT_CTX_CACHE, _LIGHT_CTX_CACHE_AT
    _MAIN_WINDOW_REF = weakref.ref(window)
    _LIGHT_CTX_CACHE = None
    _LIGHT_CTX_CACHE_AT = 0.0


def get_registered_main_window():
    if _MAIN_WINDOW_REF is None:
        return None
    try:
        return _MAIN_WINDOW_REF()
    except (ReferenceError, TypeError):
        return None


@dataclass(frozen=True)
class RuntimeContext:
    workspace: str = "unknown"
    tab_index: int = -1
    tab_title: str = ""
    is_loading: bool = False
    current_file: str = ""
    active_threads: int = 0
    max_threads: int = 0
    task_queue_size: int = 0
    mqtt_message_queue: int = 0
    throttle_level: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


def collect_runtime_context(*, include_system_metrics: bool = True) -> RuntimeContext:
    """收集当前 UI / 线程池 / MQTT 队列等上下文（失败字段保持默认）。"""
    global _LIGHT_CTX_CACHE, _LIGHT_CTX_CACHE_AT

    if not include_system_metrics:
        now_mono = time.monotonic()
        if (
            _LIGHT_CTX_CACHE is not None
            and now_mono - _LIGHT_CTX_CACHE_AT < _LIGHT_CTX_CACHE_TTL_SEC
        ):
            return _LIGHT_CTX_CACHE

    workspace = "unknown"
    tab_index = -1
    tab_title = ""
    is_loading = False
    current_file = ""
    active_threads = 0
    max_threads = 0
    task_queue_size = 0
    mqtt_message_queue = 0
    throttle_level = 0
    extra_wire: dict[str, Any] = {}

    main_window = get_registered_main_window()
    if main_window is not None:
        try:
            workspace = "mqtt"
            tm = getattr(main_window, "mqtt_tab_manager", None)
            if tm is not None:
                tab_index = int(getattr(tm, "active_tab_index", -1))
                pages = getattr(tm, "tab_pages", None) or []
                if 0 <= tab_index < len(pages):
                    page_data = pages[tab_index]
                    if isinstance(page_data, dict):
                        tab_title = str(
                            page_data.get("tab_title")
                            or page_data.get("title")
                            or ""
                        ).strip()
                        is_loading = bool(page_data.get("is_loading"))
                        current_file = str(page_data.get("current_file") or "").strip()
        except Exception:
            pass

    try:
        from utils.thread_manager import global_thread_manager

        pool = global_thread_manager.get_thread_pool_status(include_system_load=False)
        active_threads = int(pool.get("active_threads", 0))
        max_threads = int(pool.get("max_threads", 0))
        task_queue_size = int(pool.get("queue_size", 0))
    except Exception:
        pass

    if tab_title and workspace == "mqtt":
        try:
            from utils.mqtt.mqtt_manager import global_mqtt_manager

            client = None
            if global_mqtt_manager is not None:
                client = global_mqtt_manager.get_client(tab_title)
            if client is not None:
                if client.inbound_pipeline:
                    depth = client.inbound_pipeline.queue_depth
                elif getattr(client, "message_queue", None):
                    depth = len(client.message_queue)
                mqtt_message_queue = depth
                publish_queue = getattr(client, "_x_publish_queue", None)
                if publish_queue is None:
                    conn = getattr(client, "connection_manager", None)
                    publish_queue = (
                        getattr(conn, "publish_queue", None) if conn else None
                    )
                if publish_queue is not None:
                    try:
                        pq_stats = publish_queue.get_stats()
                        extra_wire = {
                            "mqtt_pub_q": pq_stats.get("queue_depth"),
                            "mqtt_pub_pending": pq_stats.get("pending"),
                            "mqtt_wire_mps": pq_stats.get("wire_msgs_per_sec"),
                            "mqtt_wire_latency_ms": pq_stats.get("avg_wire_latency_ms"),
                        }
                        from utils.mqtt_engine.publish_backpressure import (
                            publish_wire_health_snapshot,
                        )

                        extra_wire.update(publish_wire_health_snapshot(queue_stats=pq_stats))
                    except Exception:
                        extra_wire = {}
        except Exception:
            pass

    if include_system_metrics:
        try:
            from utils.system_metrics import global_system_metrics

            throttle_level = global_system_metrics.snapshot().throttle_level
        except Exception:
            pass

    ctx = RuntimeContext(
        workspace=workspace,
        tab_index=tab_index,
        tab_title=tab_title,
        is_loading=is_loading,
        current_file=current_file,
        active_threads=active_threads,
        max_threads=max_threads,
        task_queue_size=task_queue_size,
        mqtt_message_queue=mqtt_message_queue,
        throttle_level=throttle_level,
        extra=extra_wire,
    )
    if not include_system_metrics:
        _LIGHT_CTX_CACHE = ctx
        _LIGHT_CTX_CACHE_AT = time.monotonic()
    return ctx


def format_observability_suffix(
    ctx: RuntimeContext | None = None,
    *,
    extra: dict[str, Any] | None = None,
) -> str:
    """格式化告警/调试日志后缀。"""
    if ctx is None:
        ctx = collect_runtime_context(include_system_metrics=False)

    parts = [
        f"workspace={ctx.workspace}",
        f"tab={ctx.tab_index}",
    ]
    if ctx.tab_title:
        parts.append(f"title={ctx.tab_title!r}")
    if ctx.is_loading:
        parts.append("loading=1")
    if ctx.current_file:
        parts.append(f"file={ctx.current_file!r}")
    parts.extend([
        f"threads={ctx.active_threads}/{ctx.max_threads}",
        f"task_q={ctx.task_queue_size}",
    ])
    if ctx.mqtt_message_queue:
        parts.append(f"mqtt_q={ctx.mqtt_message_queue}")
    if ctx.extra.get("mqtt_pub_q") is not None:
        parts.append(f"pub_q={ctx.extra['mqtt_pub_q']}")
    if ctx.extra.get("mqtt_pub_pending"):
        parts.append(f"pub_pending={ctx.extra['mqtt_pub_pending']}")
    if ctx.extra.get("mqtt_wire_mps"):
        parts.append(f"wire_mps={ctx.extra['mqtt_wire_mps']}")
    if ctx.throttle_level:
        parts.append(f"throttle={ctx.throttle_level}")

    if extra:
        for key, value in extra.items():
            parts.append(f"{key}={value}")

    return " | ".join(parts)


def format_cpu_alert_message(
    *,
    system_cpu: float,
    process_cpu: float,
    alert_kind: str,
    ctx: RuntimeContext | None = None,
) -> str:
    """区分系统/进程 CPU 的告警文案。"""
    if alert_kind == "process":
        headline = f"本进程 CPU 持续偏高: {process_cpu:.1f}%"
    elif alert_kind == "system":
        headline = f"系统 CPU 持续偏高: {system_cpu:.1f}%"
    else:
        headline = (
            f"CPU 负载过高: system={system_cpu:.1f}% process={process_cpu:.1f}%"
        )
    return f"{headline} ({format_observability_suffix(ctx)})"


def install_main_thread_watchdog(app=None) -> bool:
    """安装主线程卡顿探测：DEBUG 细粒度 / 生产轻量 watchdog。"""
    global _WATCHDOG_INSTALLED
    if _WATCHDOG_INSTALLED:
        return False

    debug_profile = is_main_thread_profiling_enabled()
    prod_watchdog = is_production_watchdog_enabled() and not is_debug_mode()
    if not debug_profile and not prod_watchdog:
        return False

    try:
        from PyQt6.QtCore import QTimer, QObject
    except Exception:
        return False

    if debug_profile:
        interval_ms = max(50, int(os.environ.get("APP_MAIN_THREAD_PROFILE_INTERVAL_MS", "100")))
        stall_threshold_ms = max(16, int(os.environ.get("APP_MAIN_THREAD_STALL_MS", "80")))
        log_stalls_as_warning = False
    else:
        interval_ms = max(200, int(os.environ.get("APP_MAIN_THREAD_WATCHDOG_INTERVAL_MS", "500")))
        stall_threshold_ms = max(
            50, int(os.environ.get("APP_MAIN_THREAD_WATCHDOG_STALL_MS", "200"))
        )
        log_stalls_as_warning = False

    class _MainThreadWatchdog(QObject):
        def __init__(self):
            super().__init__()
            self._expected_ms = float(interval_ms)
            self._last_mono = time.perf_counter()
            self._installed_at = self._last_mono
            self._last_stall_log_at = 0.0
            self._grace_sec = max(
                0.0,
                float(os.environ.get("APP_MAIN_THREAD_WATCHDOG_GRACE_SEC", "15")),
            )
            self._stall_log_throttle_sec = max(
                0.0,
                float(os.environ.get("APP_MAIN_THREAD_WATCHDOG_LOG_THROTTLE_SEC", "30")),
            )
            self._timer = QTimer(self)
            self._timer.setInterval(interval_ms)
            self._timer.timeout.connect(self._on_tick)
            self._timer.start()

        def _on_tick(self) -> None:
            now = time.perf_counter()
            elapsed_ms = (now - self._last_mono) * 1000.0
            lag_ms = elapsed_ms - self._expected_ms
            self._last_mono = now
            if lag_ms < stall_threshold_ms:
                return
            if now - self._installed_at < self._grace_sec:
                return
            if (
                lag_ms < 1000
                and self._last_stall_log_at
                and now - self._last_stall_log_at < self._stall_log_throttle_sec
            ):
                return
            self._last_stall_log_at = now
            ctx = collect_runtime_context(include_system_metrics=False)
            message = (
                f"[MAIN_THREAD_STALL] lag={lag_ms:.0f}ms "
                f"(interval={interval_ms}ms) | {format_observability_suffix(ctx)}"
            )
            if lag_ms >= 1000:
                global_logger.warning(message)
            elif log_stalls_as_warning:
                global_logger.warning(message)
            else:
                global_logger.debug(message)

    if app is None:
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance()
    if app is None:
        return False

    watchdog = _MainThreadWatchdog()
    watchdog.setParent(app)
    _WATCHDOG_INSTALLED = True
    mode = "debug" if debug_profile else "production"
    global_logger.debug(
        f"主线程卡顿探测已启用({mode}): interval={interval_ms}ms stall>={stall_threshold_ms}ms"
    )
    return True


def collect_mqtt_publish_wire_metrics() -> dict[str, Any]:
    """收集所有 Tab 的 MQTT publish 队列 wire 指标。"""
    tabs: dict[str, Any] = {}
    aggregate = {
        "tab_count": 0,
        "total_queue_depth": 0,
        "total_pending": 0,
        "total_async_rejected": 0,
        "total_wire_hooks_pending": 0,
        "max_wire_msgs_per_sec": 0.0,
        "any_backlogged": False,
        "max_wire_hooks_pending": 0,
        "publish_tier": "default",
        "reconnect_scheduled_count": 0,
        "max_broker_fault_cooldown_sec": 0.0,
        "disconnected_defer_count": 0,
    }
    try:
        from utils.mqtt_engine.publish_backpressure import (
            disconnected_defer_count,
            publish_tier,
        )

        aggregate["publish_tier"] = publish_tier()
        aggregate["disconnected_defer_count"] = disconnected_defer_count()
    except Exception:
        pass

    try:
        from utils.mqtt.mqtt_manager import global_mqtt_manager
    except Exception:
        return {"aggregate": aggregate, "tabs": tabs}

    if global_mqtt_manager is None:
        return {"aggregate": aggregate, "tabs": tabs}

    try:
        client_map = getattr(global_mqtt_manager, "clients", None) or {}
        for tab_title, client in client_map.items():
            publish_queue = getattr(client, "_x_publish_queue", None)
            if publish_queue is None:
                conn = getattr(client, "connection_manager", None)
                publish_queue = getattr(conn, "publish_queue", None) if conn else None
            if publish_queue is None:
                continue
            try:
                stats = publish_queue.get_stats()
            except Exception:
                continue
            tabs[str(tab_title)] = stats
            aggregate["tab_count"] += 1
            aggregate["total_queue_depth"] += int(stats.get("queue_depth") or 0)
            aggregate["total_pending"] += int(stats.get("pending") or 0)
            aggregate["total_async_rejected"] += int(stats.get("async_rejected") or 0)
            hooks_pending = int(stats.get("wire_hooks_pending") or 0)
            aggregate["total_wire_hooks_pending"] += hooks_pending
            if hooks_pending > aggregate.get("max_wire_hooks_pending", 0):
                aggregate["max_wire_hooks_pending"] = hooks_pending
            mps = float(stats.get("wire_msgs_per_sec") or 0)
            if mps > aggregate["max_wire_msgs_per_sec"]:
                aggregate["max_wire_msgs_per_sec"] = mps
            if float(stats.get("backlog_ratio") or 0) >= 0.8:
                aggregate["any_backlogged"] = True
            conn = getattr(client, "connection_manager", None)
            if conn is not None:
                if getattr(conn, "_reconnect_scheduled", False):
                    aggregate["reconnect_scheduled_count"] += 1
                cooldown_sec = 0.0
                if hasattr(conn, "_cooldown_remaining_sec"):
                    cooldown_sec = float(conn._cooldown_remaining_sec())
                if cooldown_sec > aggregate["max_broker_fault_cooldown_sec"]:
                    aggregate["max_broker_fault_cooldown_sec"] = cooldown_sec
        from utils.mqtt_engine.publish_backpressure import publish_wire_health_snapshot

        aggregate["health"] = publish_wire_health_snapshot()
    except Exception:
        pass

    return {"aggregate": aggregate, "tabs": tabs}
