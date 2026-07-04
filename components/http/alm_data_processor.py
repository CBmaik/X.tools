from __future__ import annotations

from typing import Any, Callable, List

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal


class DataProcessSignals(QObject):
    data_processed = pyqtSignal(int, list)
    generic_processed = pyqtSignal(object)
    error = pyqtSignal(int, str)


class GenericProcessTask(QRunnable):
    def __init__(
        self,
        process_fn: Callable[[], Any],
        result_handler: Callable[[Any], None],
        signals: DataProcessSignals,
    ):
        super().__init__()
        self.process_fn = process_fn
        self.result_handler = result_handler
        self.signals = signals

    def run(self) -> None:
        try:
            result = self.process_fn()
            self.signals.generic_processed.emit(result)
        except Exception as exc:
            self.signals.error.emit(0, str(exc))


class TestPlanProcessTask(QRunnable):
    def __init__(
        self,
        tab_index: int,
        rows: List[Any],
        signals: DataProcessSignals,
    ):
        super().__init__()
        self.tab_index = tab_index
        self.rows = rows
        self.signals = signals

    def run(self) -> None:
        try:
            from components.http.alm_test_plan_case_step_db import (
                enrich_test_plan_list_rows_with_step_stats,
            )
            from components.http.alm_test_plan_db import sort_test_plan_rows_by_create_time

            enriched = enrich_test_plan_list_rows_with_step_stats(list(self.rows))
            sorted_rows = sort_test_plan_rows_by_create_time(enriched)
            self.signals.data_processed.emit(self.tab_index, sorted_rows)
        except Exception as exc:
            self.signals.error.emit(self.tab_index, str(exc))


class MemberCardProcessTask(QRunnable):
    def __init__(
        self,
        records: List[dict],
        count_key: str,
        identity_fn: Callable[[dict], str],
        merge_keys_fn: Callable[[dict], List[str]],
        signals: DataProcessSignals,
    ):
        super().__init__()
        self.records = records
        self.count_key = count_key
        self.identity_fn = identity_fn
        self.merge_keys_fn = merge_keys_fn
        self.signals = signals

    def run(self) -> None:
        try:
            counts: dict[str, int] = {}
            for record in self.records:
                total = int(record.get(self.count_key, 0) or 0)
                if total <= 0 and self.count_key not in record:
                    continue
                identity = self.identity_fn(record)
                counts[identity] = max(counts.get(identity, 0), total)
                for merge_key in self.merge_keys_fn(record):
                    counts[merge_key] = max(counts.get(merge_key, 0), total)
            self.signals.generic_processed.emit(counts)
        except Exception as exc:
            self.signals.error.emit(0, str(exc))


class AlmDataProcessor(QObject):
    data_processed = pyqtSignal(int, list)
    generic_processed = pyqtSignal(object)
    error = pyqtSignal(int, str)

    def __init__(self, parent: QObject = None):
        super().__init__(parent)
        self._signals = DataProcessSignals()
        self._signals.data_processed.connect(self.data_processed)
        self._signals.generic_processed.connect(self.generic_processed)
        self._signals.error.connect(self.error)

    def process_test_plan_rows(self, tab_index: int, rows: List[Any]) -> None:
        task = TestPlanProcessTask(tab_index, rows, self._signals)
        from components.http.alm_task_scheduler import AlmTaskScheduler, TaskPriority, TaskType

        scheduler = self._get_scheduler()
        scheduler.schedule(
            task,
            priority=TaskPriority.MEDIUM,
            task_type=TaskType.DATA_PROCESS,
            merge_key=f"data_process_test_plan_{tab_index}",
        )

    def process_member_card_counts(
        self,
        records: List[dict],
        count_key: str,
        identity_fn: Callable[[dict], str],
        merge_keys_fn: Callable[[dict], List[str]],
    ) -> None:
        task = MemberCardProcessTask(records, count_key, identity_fn, merge_keys_fn, self._signals)
        from components.http.alm_task_scheduler import AlmTaskScheduler, TaskPriority, TaskType

        scheduler = self._get_scheduler()
        scheduler.schedule(
            task,
            priority=TaskPriority.MEDIUM,
            task_type=TaskType.DATA_PROCESS,
        )

    def run_generic_process(
        self,
        process_fn: Callable[[], Any],
        result_handler: Callable[[Any], None],
    ) -> None:
        task = GenericProcessTask(process_fn, result_handler, self._signals)
        from components.http.alm_task_scheduler import AlmTaskScheduler, TaskPriority, TaskType

        scheduler = self._get_scheduler()
        scheduler.schedule(
            task,
            priority=TaskPriority.MEDIUM,
            task_type=TaskType.DATA_PROCESS,
        )

    def _get_scheduler(self) -> "AlmTaskScheduler":
        from components.http.alm_task_scheduler import AlmTaskScheduler

        parent = self.parent()
        if parent is not None and hasattr(parent, "_alm_task_scheduler"):
            return getattr(parent, "_alm_task_scheduler")

        return AlmTaskScheduler()
