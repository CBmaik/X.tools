from __future__ import annotations

import threading
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set

from PyQt6.QtCore import QObject, QThreadPool, QRunnable, pyqtSignal


class TaskPriority(Enum):
    HIGH = 0
    MEDIUM = 1
    LOW = 2


class TaskType(Enum):
    DB_LOAD = "db_load"
    MEMBERS_REFRESH = "members_refresh"
    DATA_PROCESS = "data_process"
    NETWORK = "network"
    OTHER = "other"


class ScheduledTask:
    def __init__(
        self,
        runnable: QRunnable,
        priority: TaskPriority = TaskPriority.MEDIUM,
        task_type: TaskType = TaskType.OTHER,
        merge_key: str = "",
        on_finished: Optional[Callable[[Any], None]] = None,
    ):
        self.runnable = runnable
        self.priority = priority
        self.task_type = task_type
        self.merge_key = merge_key
        self.on_finished = on_finished
        self.cancelled = False
        self._lock = threading.Lock()

    def cancel(self) -> None:
        with self._lock:
            self.cancelled = True
        cancel = getattr(self.runnable, "cancel", None)
        if callable(cancel):
            try:
                cancel()
            except Exception:
                pass

    def is_cancelled(self) -> bool:
        with self._lock:
            return self.cancelled


_COMPLETION_SIGNAL_NAMES = (
    "finished",
    "error",
    "single_tab_loaded",
    "all_tabs_loaded",
    "counts_loaded",
    "data_processed",
    "generic_processed",
    "creator_options_loaded",
    "period_options_loaded",
    "assignee_options_loaded",
    "metrics_loaded",
    "trends_loaded",
    "sprint_options_loaded",
    "month_options_loaded",
    "escape_defect_options_loaded",
    "escape_year_options_loaded",
    "project_options_loaded",
    "situation_built",
)


def resolve_alm_task_scheduler(obj: QObject | None) -> "AlmTaskScheduler":
    """Walk QObject parents / host attrs for shared scheduler; else process singleton."""
    current = obj
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        scheduler = getattr(current, "_alm_task_scheduler", None)
        if isinstance(scheduler, AlmTaskScheduler):
            return scheduler

        for attr in ("_main_window", "main_window"):
            host = getattr(current, attr, None)
            if host is None or id(host) in seen:
                continue
            scheduler = getattr(host, "_alm_task_scheduler", None)
            if isinstance(scheduler, AlmTaskScheduler):
                return scheduler
            nested = getattr(host, "_main_window", None)
            if nested is not None and id(nested) not in seen:
                scheduler = getattr(nested, "_alm_task_scheduler", None)
                if isinstance(scheduler, AlmTaskScheduler):
                    return scheduler

        parent_attr = getattr(type(current), "parent", None)
        if callable(parent_attr):
            try:
                current = parent_attr(current)
            except Exception:
                break
        else:
            break
    return _fallback_scheduler()


_fallback_instance: AlmTaskScheduler | None = None
_fallback_lock = threading.Lock()


def _fallback_scheduler() -> "AlmTaskScheduler":
    global _fallback_instance
    with _fallback_lock:
        if _fallback_instance is None:
            _fallback_instance = AlmTaskScheduler()
        return _fallback_instance


def shutdown_fallback_scheduler(*, wait_ms: int = 1500) -> None:
    global _fallback_instance
    with _fallback_lock:
        instance = _fallback_instance
        _fallback_instance = None
    if instance is not None:
        try:
            instance.cancel_tasks()
            instance.shutdown(wait_ms=wait_ms)
        except Exception:
            pass


class AlmTaskScheduler(QObject):
    task_completed = pyqtSignal(object)
    _pump_queue = pyqtSignal()

    def __init__(self, parent: QObject = None, *, max_thread_count: int = 4):
        super().__init__(parent)
        # Private pool so ALM/BI/fallback never fight over globalInstance().setMaxThreadCount.
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(max(1, int(max_thread_count)))
        self._owns_pool = True

        self._task_queue: List[ScheduledTask] = []
        self._running_tasks: Set[ScheduledTask] = set()
        self._pending_merges: Dict[str, ScheduledTask] = {}
        self._lock = threading.Lock()
        self._shutting_down = False
        self._pump_queue.connect(self._try_schedule_next)

        self._max_concurrent_by_type: Dict[TaskType, int] = {
            TaskType.DB_LOAD: 2,
            TaskType.MEMBERS_REFRESH: 1,
            TaskType.DATA_PROCESS: 2,
            TaskType.NETWORK: 2,
            TaskType.OTHER: 2,
        }

    def schedule(
        self,
        runnable: QRunnable,
        *,
        priority: TaskPriority = TaskPriority.MEDIUM,
        task_type: TaskType = TaskType.OTHER,
        merge_key: str = "",
        on_finished: Optional[Callable[[Any], None]] = None,
    ) -> ScheduledTask:
        with self._lock:
            if self._shutting_down:
                task = ScheduledTask(
                    runnable=runnable,
                    priority=priority,
                    task_type=task_type,
                    merge_key=merge_key,
                    on_finished=on_finished,
                )
                task.cancel()
                return task

            if merge_key and merge_key in self._pending_merges:
                old_task = self._pending_merges[merge_key]
                old_task.cancel()
                self._task_queue.remove(old_task)

            task = ScheduledTask(
                runnable=runnable,
                priority=priority,
                task_type=task_type,
                merge_key=merge_key,
                on_finished=on_finished,
            )

            if merge_key:
                self._pending_merges[merge_key] = task

            self._task_queue.append(task)
            self._task_queue.sort(key=lambda t: t.priority.value)

        self._try_schedule_next()
        return task

    def cancel_tasks(self, task_type: Optional[TaskType] = None) -> None:
        with self._lock:
            to_cancel = []
            for task in self._task_queue:
                if task_type is None or task.task_type == task_type:
                    task.cancel()
                    to_cancel.append(task)
                    if task.merge_key:
                        self._pending_merges.pop(task.merge_key, None)

            for task in to_cancel:
                self._task_queue.remove(task)

            for task in list(self._running_tasks):
                if task_type is None or task.task_type == task_type:
                    task.cancel()

    def cancel_by_merge_key(self, merge_key: str) -> None:
        with self._lock:
            if merge_key in self._pending_merges:
                task = self._pending_merges.pop(merge_key)
                task.cancel()
                if task in self._task_queue:
                    self._task_queue.remove(task)
            for task in list(self._running_tasks):
                if task.merge_key == merge_key:
                    task.cancel()

    def is_busy(self, task_type: TaskType) -> bool:
        with self._lock:
            running_count = sum(1 for t in self._running_tasks if t.task_type == task_type)
            return running_count >= self._max_concurrent_by_type.get(task_type, 2)

    def running_task_count(self) -> int:
        with self._lock:
            return len(self._running_tasks)

    def _try_schedule_next(self) -> None:
        while True:
            with self._lock:
                if self._shutting_down:
                    return
                if not self._task_queue:
                    return

                if self._thread_pool.activeThreadCount() >= self._thread_pool.maxThreadCount():
                    return

                next_task = None
                for task in self._task_queue:
                    if task.is_cancelled():
                        self._task_queue.remove(task)
                        if task.merge_key:
                            self._pending_merges.pop(task.merge_key, None)
                        continue

                    running_count = sum(1 for t in self._running_tasks if t.task_type == task.task_type)
                    max_concurrent = self._max_concurrent_by_type.get(task.task_type, 2)
                    if running_count < max_concurrent:
                        next_task = task
                        self._task_queue.remove(task)
                        if task.merge_key:
                            self._pending_merges.pop(task.merge_key, None)
                        self._running_tasks.add(task)
                        break

                if next_task is None:
                    return

            self._run_task(next_task)

    def _run_task(self, task: ScheduledTask) -> None:
        done = {"cleared": False}
        runnable = task.runnable
        expected_generation = getattr(runnable, "generation", None)
        original_run = getattr(runnable, "run", None)

        def _clear_running() -> None:
            with self._lock:
                if done["cleared"]:
                    return
                done["cleared"] = True
                self._running_tasks.discard(task)
            self.task_completed.emit(task.task_type)
            # 从任意线程安全泵回主线程调度下一项
            self._pump_queue.emit()

        def _on_task_finished(*_args: Any) -> None:
            # 共享 signals 时，兄弟任务的 loaded/error 也会打到本回调。
            # 有 generation：必须以首参匹配才收尾。
            # 无 generation：禁止因共享 signal 误清槽位，仅靠 run() finally 释放。
            if expected_generation is None:
                return
            if not _args:
                return
            try:
                if int(_args[0]) != int(expected_generation):
                    return
            except (TypeError, ValueError):
                return
            if task.on_finished and not task.is_cancelled():
                try:
                    task.on_finished(_args[0] if _args else None)
                except Exception:
                    pass
            _clear_running()

        signals = getattr(runnable, "signals", None)
        if signals is not None:
            for name in _COMPLETION_SIGNAL_NAMES:
                signal = getattr(signals, name, None)
                if signal is not None and hasattr(signal, "connect"):
                    signal.connect(_on_task_finished)

        # 信号未达或异常时仍释放槽位，避免 DB_LOAD 槽位被占满后后续趋势任务永不执行
        if callable(original_run):

            def _guarded_run() -> None:
                try:
                    if task.is_cancelled():
                        return
                    original_run()
                finally:
                    _clear_running()

            runnable.run = _guarded_run  # type: ignore[method-assign]

        self._thread_pool.start(runnable)

    def set_max_concurrent(self, task_type: TaskType, max_count: int) -> None:
        with self._lock:
            self._max_concurrent_by_type[task_type] = max(max_count, 1)

    def shutdown(self, *, wait_ms: int = 1500) -> None:
        with self._lock:
            self._shutting_down = True
        self.cancel_tasks()
        try:
            self._thread_pool.clear()
            self._thread_pool.waitForDone(max(0, int(wait_ms)))
        except Exception:
            pass
