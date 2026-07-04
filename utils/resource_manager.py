"""资源管理器：策略层，采样与背压统一委托 SystemMetrics。"""

import time

from utils.logger import global_logger
from utils.system_metrics import SystemMetrics, global_system_metrics


class ResourceManager:
    """
    资源管理器 - 对外保留原有 API，内部单一真相源为 global_system_metrics。
    """

    MEMORY_CRITICAL_THRESHOLD_MB = SystemMetrics.MEMORY_CRITICAL_THRESHOLD_MB
    CPU_HIGH_THRESHOLD = SystemMetrics.CPU_HIGH_THRESHOLD
    CPU_MEDIUM_THRESHOLD = SystemMetrics.CPU_MEDIUM_THRESHOLD
    MEM_HIGH_THRESHOLD = SystemMetrics.MEM_HIGH_THRESHOLD
    MEM_MEDIUM_THRESHOLD = SystemMetrics.MEM_MEDIUM_THRESHOLD
    STARTUP_GRACE_PERIOD_SEC = SystemMetrics.STARTUP_GRACE_PERIOD_SEC

    def __init__(self) -> None:
        self._critical_log_times: dict[str, float] = {}

    def _in_startup_grace_period(self) -> bool:
        return global_system_metrics.snapshot().in_startup_grace

    def get_suggested_io_worker_threads(self) -> int:
        return global_system_metrics.suggested_io_worker_threads()

    @staticmethod
    def get_safe_thread_count() -> int:
        try:
            return global_resource_manager.get_suggested_io_worker_threads()
        except Exception as e:
            global_logger.error(f"获取安全线程数失败: {e}")
            return 4

    def get_resource_status(self, force_refresh: bool = False) -> dict:
        snap = global_system_metrics.snapshot(force_refresh=force_refresh)
        return {
            "cpu_percent": snap.cpu_percent,
            "mem_percent": snap.mem_percent,
            "available_mem_mb": snap.available_mem_mb,
            "process_cpu_percent": snap.process_cpu_percent,
            "is_cpu_high": snap.is_cpu_high,
            "is_mem_high": snap.is_mem_high,
            "is_process_cpu_high": snap.is_process_cpu_high,
            "is_critical": snap.is_critical,
            "is_sustained_high_cpu": snap.is_sustained_high_cpu,
            "is_sustained_high_process_cpu": snap.is_sustained_high_process_cpu,
            "should_throttle_ui": snap.should_throttle_ui,
            "throttle_level": snap.throttle_level,
            "timestamp": snap.timestamp,
            "load_trend": snap.load_trend,
        }

    def get_load_trend(self) -> str:
        return global_system_metrics.load_trend()

    def should_use_lightweight_mode(self) -> bool:
        """与 should_throttle_ui 等价，保留旧接口。"""
        snap = global_system_metrics.snapshot()
        if snap.in_startup_grace:
            return False

        if snap.is_critical:
            now = time.time()
            if now - self._critical_log_times.get("_lightweight_log", 0.0) > 60.0:
                self._critical_log_times["_lightweight_log"] = now
                from utils.observability import collect_runtime_context, format_observability_suffix

                ctx = collect_runtime_context(include_system_metrics=False)
                global_logger.warning(
                    f"系统资源紧张，建议启用轻量模式: "
                    f"system_cpu={snap.cpu_percent}% "
                    f"process_cpu={snap.process_cpu_percent:.1f}% "
                    f"mem={snap.available_mem_mb:.0f}MB可用 "
                    f"({format_observability_suffix(ctx)})"
                )
        return snap.should_throttle_ui

    def should_throttle_ui(self) -> bool:
        return global_system_metrics.snapshot().should_throttle_ui

    def get_adaptive_batch_size(self, base_size: int = 20) -> int:
        return global_system_metrics.adaptive_batch_size(base_size)

    def log_resource_warning_if_needed(self, operation: str = "") -> None:
        snap = global_system_metrics.snapshot()
        if snap.in_startup_grace:
            return

        from utils.observability import collect_runtime_context, format_observability_suffix

        ctx = collect_runtime_context(include_system_metrics=False)
        ctx_suffix = format_observability_suffix(ctx)
        now = time.time()
        throttle_sec = 45.0
        op_key = operation or "default"

        if snap.is_critical:
            last = self._critical_log_times.get(op_key, 0.0)
            if now - last < throttle_sec:
                return
            self._critical_log_times[op_key] = now
            global_logger.error(
                f"[资源告警] {operation} - 系统资源严重不足! "
                f"system_cpu={snap.cpu_percent}% "
                f"process_cpu={snap.process_cpu_percent:.1f}% "
                f"mem={snap.available_mem_mb:.0f}MB可用 ({snap.mem_percent}%已用) "
                f"({ctx_suffix})"
            )
        elif snap.is_cpu_high or snap.is_mem_high or snap.is_process_cpu_high:
            warn_key = f"warn:{op_key}"
            last_w = self._critical_log_times.get(warn_key, 0.0)
            if now - last_w < throttle_sec:
                return
            self._critical_log_times[warn_key] = now
            global_logger.warning(
                f"[资源提醒] {operation} - 系统负载较高: "
                f"system_cpu={snap.cpu_percent}% "
                f"process_cpu={snap.process_cpu_percent:.1f}% "
                f"mem={snap.mem_percent}% ({ctx_suffix})"
            )


global_resource_manager = ResourceManager()
