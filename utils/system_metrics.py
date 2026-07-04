"""统一系统指标：非阻塞采样、持续高负载判定、UI 背压参数。"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Literal

import psutil

from utils.logger import global_logger

LoadTrend = Literal["rising", "falling", "stable"]


@dataclass(frozen=True)
class MetricsSnapshot:
    cpu_percent: float
    mem_percent: float
    available_mem_mb: float
    process_cpu_percent: float
    timestamp: float
    is_cpu_high: bool
    is_mem_high: bool
    is_critical: bool
    load_trend: LoadTrend
    in_startup_grace: bool
    is_sustained_high_cpu: bool
    is_sustained_high_process_cpu: bool
    is_process_cpu_high: bool
    throttle_level: int
    should_throttle_ui: bool


class SystemMetrics:
    """全局唯一的系统资源快照与背压决策源。"""

    MEMORY_CRITICAL_THRESHOLD_MB = 100
    CPU_HIGH_THRESHOLD = 80
    CPU_MEDIUM_THRESHOLD = 60
    CPU_SUSTAINED_THRESHOLD = 90
    PROCESS_CPU_SUSTAINED_THRESHOLD = 70
    MEM_HIGH_THRESHOLD = 85
    MEM_MEDIUM_THRESHOLD = 70

    STARTUP_GRACE_PERIOD_SEC = 15.0
    CACHE_INTERVAL_NORMAL = 5.0
    CACHE_INTERVAL_FORCE = 0.5
    HISTORY_LENGTH = 60
    SUSTAINED_CPU_SAMPLES = 2

    def __init__(self) -> None:
        self._startup_time = time.time()
        self._last_refresh_at = 0.0
        self._lock = threading.Lock()

        self._cpu_percent = 0.0
        self._mem_percent = 0.0
        self._available_mem_mb = 0.0
        self._process_cpu_percent = 0.0

        self._cpu_history: deque[float] = deque(maxlen=self.HISTORY_LENGTH)
        self._mem_history: deque[float] = deque(maxlen=self.HISTORY_LENGTH)
        self._high_cpu_streak = 0
        self._high_process_cpu_streak = 0
        self._cached_snapshot: MetricsSnapshot | None = None

        try:
            psutil.cpu_percent(interval=None)
            psutil.Process(os.getpid()).cpu_percent(None)
        except Exception:
            pass

    def _in_startup_grace_period(self) -> bool:
        return (time.time() - self._startup_time) < self.STARTUP_GRACE_PERIOD_SEC

    def _load_trend(self) -> LoadTrend:
        if len(self._cpu_history) < 10:
            return "stable"
        try:
            recent = list(self._cpu_history)[-10:]
            recent_avg = sum(recent) / len(recent)
            if len(self._cpu_history) >= 20:
                older = list(self._cpu_history)[-20:-10]
                older_avg = sum(older) / len(older)
            else:
                older_avg = recent_avg
            if recent_avg > older_avg * 1.1:
                return "rising"
            if recent_avg < older_avg * 0.9:
                return "falling"
            return "stable"
        except Exception:
            return "stable"

    def _compute_flags(self) -> tuple[bool, bool, bool]:
        is_cpu_high = self._cpu_percent > self.CPU_HIGH_THRESHOLD
        is_mem_high = self._mem_percent > self.MEM_HIGH_THRESHOLD
        is_critical = (
            self._available_mem_mb < self.MEMORY_CRITICAL_THRESHOLD_MB
            or (
                self._cpu_percent > 92
                and self._mem_percent > self.MEM_HIGH_THRESHOLD
            )
        )
        return is_cpu_high, is_mem_high, is_critical

    def _compute_throttle_level(
        self, *, is_cpu_high: bool, is_mem_high: bool, is_critical: bool
    ) -> int:
        if self._in_startup_grace_period():
            return 0
        if is_critical or (
            self._high_cpu_streak >= self.SUSTAINED_CPU_SAMPLES
            and self._cpu_percent >= self.CPU_SUSTAINED_THRESHOLD
        ) or (
            self._high_process_cpu_streak >= self.SUSTAINED_CPU_SAMPLES
            and self._process_cpu_percent >= self.PROCESS_CPU_SUSTAINED_THRESHOLD
        ):
            return 2
        if is_cpu_high or is_mem_high:
            return 1
        if self._load_trend() == "rising" and self._cpu_percent > self.CPU_MEDIUM_THRESHOLD:
            return 1
        return 0

    def _refresh(self, *, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_refresh_at < self.CACHE_INTERVAL_NORMAL:
            return

        try:
            cpu = float(psutil.cpu_percent(interval=None))
            mem = psutil.virtual_memory()
            proc_cpu = float(psutil.Process(os.getpid()).cpu_percent(None))
        except Exception as e:
            global_logger.warning(f"SystemMetrics 采样失败: {e}")
            return

        self._cpu_percent = cpu
        self._mem_percent = float(mem.percent)
        self._available_mem_mb = float(mem.available) / (1024 * 1024)
        self._process_cpu_percent = proc_cpu
        self._cpu_history.append(self._cpu_percent)
        self._mem_history.append(self._mem_percent)

        if self._cpu_percent >= self.CPU_SUSTAINED_THRESHOLD:
            self._high_cpu_streak += 1
        else:
            self._high_cpu_streak = 0

        if self._process_cpu_percent >= self.PROCESS_CPU_SUSTAINED_THRESHOLD:
            self._high_process_cpu_streak += 1
        else:
            self._high_process_cpu_streak = 0

        self._last_refresh_at = now

    def snapshot(self, *, force_refresh: bool = False) -> MetricsSnapshot:
        with self._lock:
            refresh_at_before = self._last_refresh_at
            self._refresh(force=force_refresh)
            if (
                not force_refresh
                and self._cached_snapshot is not None
                and self._last_refresh_at == refresh_at_before
            ):
                return self._cached_snapshot
            is_cpu_high, is_mem_high, is_critical = self._compute_flags()
            in_grace = self._in_startup_grace_period()
            sustained_system = (
                not in_grace
                and self._high_cpu_streak >= self.SUSTAINED_CPU_SAMPLES
                and self._cpu_percent >= self.CPU_SUSTAINED_THRESHOLD
            )
            sustained_process = (
                not in_grace
                and self._high_process_cpu_streak >= self.SUSTAINED_CPU_SAMPLES
                and self._process_cpu_percent >= self.PROCESS_CPU_SUSTAINED_THRESHOLD
            )
            is_process_cpu_high = (
                self._process_cpu_percent >= self.PROCESS_CPU_SUSTAINED_THRESHOLD
            )
            level = self._compute_throttle_level(
                is_cpu_high=is_cpu_high,
                is_mem_high=is_mem_high,
                is_critical=is_critical,
            )
            should_throttle = (
                not in_grace
                and (
                    is_critical
                    or is_cpu_high
                    or is_mem_high
                    or sustained_system
                    or sustained_process
                )
            )
            self._cached_snapshot = MetricsSnapshot(
                cpu_percent=self._cpu_percent,
                mem_percent=self._mem_percent,
                available_mem_mb=self._available_mem_mb,
                process_cpu_percent=self._process_cpu_percent,
                timestamp=self._last_refresh_at or time.time(),
                is_cpu_high=is_cpu_high,
                is_mem_high=is_mem_high,
                is_critical=is_critical,
                load_trend=self._load_trend(),
                in_startup_grace=in_grace,
                is_sustained_high_cpu=sustained_system,
                is_sustained_high_process_cpu=sustained_process,
                is_process_cpu_high=is_process_cpu_high,
                throttle_level=level,
                should_throttle_ui=should_throttle,
            )
            return self._cached_snapshot

    def is_sustained_high_cpu(self) -> bool:
        return self.snapshot().is_sustained_high_cpu

    def should_throttle_ui(self) -> bool:
        return self.snapshot().should_throttle_ui

    def throttle_level(self) -> int:
        return self.snapshot().throttle_level

    def load_trend(self) -> LoadTrend:
        return self.snapshot().load_trend

    # --- UI 背压参数（单次 snapshot，避免同帧多次加锁）---

    def ui_timer_interval_multiplier(self) -> float:
        level = self.snapshot().throttle_level
        if level >= 2:
            return 2.0
        if level >= 1:
            return 1.5
        return 1.0

    def ui_log_append_chunk_limit(self, default: int = 80) -> int:
        level = self.snapshot().throttle_level
        base = max(1, int(default))
        if level >= 2:
            return max(10, base // 4)
        if level >= 1:
            return max(20, base // 2)
        return base

    def ui_visible_widgets_per_pass(self, default: int = 14) -> int:
        level = self.snapshot().throttle_level
        base = max(1, int(default))
        if level >= 2:
            return max(4, base // 3)
        if level >= 1:
            return max(7, base // 2)
        return base

    def ui_merge_window_ms(self, default: int = 50) -> int:
        level = self.snapshot().throttle_level
        if level >= 2:
            return max(default, 120)
        if level >= 1:
            return max(default, 80)
        return default

    def suggested_io_worker_threads(self) -> int:
        snap = self.snapshot()
        if snap.is_cpu_high or snap.is_mem_high:
            return 2 if (snap.is_critical or snap.throttle_level >= 2) else 4
        if snap.cpu_percent > self.CPU_MEDIUM_THRESHOLD or snap.mem_percent > self.MEM_MEDIUM_THRESHOLD:
            return 4
        return 6

    def adaptive_batch_size(self, base_size: int = 20) -> int:
        if self._in_startup_grace_period():
            return base_size
        snap = self.snapshot()
        if snap.is_critical:
            return max(5, base_size // 4)
        if snap.is_cpu_high or snap.is_mem_high:
            return max(10, base_size // 2)
        return base_size


global_system_metrics = SystemMetrics()
