from __future__ import annotations

import threading
from collections import defaultdict
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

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

    def is_cancelled(self) -> bool:
        with self._lock:
            return self.cancelled


class AlmTaskScheduler(QObject):
    task_completed = pyqtSignal(TaskType)

    def __init__(self, parent: QObject = None):
        super().__init__(parent)
        self._thread_pool = QThreadPool.globalInstance()
        self._thread_pool.setMaxThreadCount(4)

        self._task_queue: List[ScheduledTask] = []
        self._running_tasks: Set[ScheduledTask] = set()
        self._pending_merges: Dict[str, ScheduledTask] = {}
        self._lock = threading.Lock()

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

    def cancel_by_merge_key(self, merge_key: str) -> None:
        with self._lock:
            if merge_key in self._pending_merges:
                task = self._pending_merges.pop(merge_key)
                task.cancel()
                if task in self._task_queue:
                    self._task_queue.remove(task)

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
        def _on_task_finished(result: Any = None) -> None:
            with self._lock:
                self._running_tasks.discard(task)

            if task.on_finished and not task.is_cancelled():
                try:
                    task.on_finished(result)
                except Exception:
                    pass

            self.task_completed.emit(task.task_type)
            self._try_schedule_next()

        runnable = task.runnable

        if hasattr(runnable, "signals") and hasattr(runnable.signals, "finished"):
            runnable.signals.finished.connect(_on_task_finished)

        if hasattr(runnable, "signals") and hasattr(runnable.signals, "error"):
            runnable.signals.error.connect(_on_task_finished)

        self._thread_pool.start(runnable)

    def set_max_concurrent(self, task_type: TaskType, max_count: int) -> None:
        with self._lock:
            self._max_concurrent_by_type[task_type] = max(max_count, 1)

    def shutdown(self) -> None:
        self.cancel_tasks()
        self._thread_pool.waitForDone()
