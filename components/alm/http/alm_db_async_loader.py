from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from components.alm.http.alm_task_store import (
    load_alm_defect_table_rows,
    load_alm_test_case_table_rows,
    load_alm_test_plan_table_rows,
    load_alm_work_item_table_rows,
)
from components.alm.http.alm_ui_constants import (
    ALM_TAB_DEFECTS,
    ALM_TAB_TEST_CASE,
    ALM_TAB_TEST_PLAN,
    ALM_TAB_WORK_ITEMS,
    AlmTaskRow,
)


class AlmDbLoadSignals(QObject):
    single_tab_loaded = pyqtSignal(int, list)
    all_tabs_loaded = pyqtSignal(dict)
    error = pyqtSignal(int, str)


class AlmDbSingleTabLoadTask(QRunnable):
    def __init__(
        self,
        tab_index: int,
        filter_kwargs: Dict[str, Any],
        signals: AlmDbLoadSignals,
    ):
        super().__init__()
        self.tab_index = tab_index
        self.filter_kwargs = filter_kwargs
        self.signals = signals

    def run(self) -> None:
        try:
            rows: List[AlmTaskRow] = []
            if self.tab_index == ALM_TAB_DEFECTS:
                rows = load_alm_defect_table_rows(**self.filter_kwargs)
            elif self.tab_index == ALM_TAB_TEST_PLAN:
                rows = load_alm_test_plan_table_rows(**self.filter_kwargs)
                from components.alm.http.alm_test_plan_case_step_db import (
                    enrich_test_plan_list_rows_with_step_stats,
                )
                from components.alm.http.alm_test_plan_db import sort_test_plan_rows_by_create_time

                rows = sort_test_plan_rows_by_create_time(
                    enrich_test_plan_list_rows_with_step_stats(list(rows))
                )
            elif self.tab_index == ALM_TAB_TEST_CASE:
                rows = load_alm_test_case_table_rows(**self.filter_kwargs)
            else:
                rows = load_alm_work_item_table_rows(**self.filter_kwargs)
            self.signals.single_tab_loaded.emit(self.tab_index, rows)
        except Exception as exc:
            self.signals.error.emit(self.tab_index, str(exc))


class AlmDbAllTabsLoadTask(QRunnable):
    def __init__(
        self,
        tab_indices: List[int],
        filter_kwargs_map: Dict[int, Dict[str, Any]],
        signals: AlmDbLoadSignals,
    ):
        super().__init__()
        self.tab_indices = tab_indices
        self.filter_kwargs_map = filter_kwargs_map
        self.signals = signals

    def run(self) -> None:
        results: Dict[int, List[AlmTaskRow]] = {}
        for tab_index in self.tab_indices:
            try:
                filter_kwargs = self.filter_kwargs_map.get(tab_index, {})
                rows: List[AlmTaskRow] = []
                if tab_index == ALM_TAB_DEFECTS:
                    rows = load_alm_defect_table_rows(**filter_kwargs)
                elif tab_index == ALM_TAB_TEST_PLAN:
                    rows = load_alm_test_plan_table_rows(**filter_kwargs)
                    from components.alm.http.alm_test_plan_case_step_db import (
                        enrich_test_plan_list_rows_with_step_stats,
                    )
                    from components.alm.http.alm_test_plan_db import sort_test_plan_rows_by_create_time

                    rows = sort_test_plan_rows_by_create_time(
                        enrich_test_plan_list_rows_with_step_stats(list(rows))
                    )
                elif tab_index == ALM_TAB_TEST_CASE:
                    rows = load_alm_test_case_table_rows(**filter_kwargs)
                else:
                    rows = load_alm_work_item_table_rows(**filter_kwargs)
                results[tab_index] = rows
            except Exception:
                results[tab_index] = []

        self.signals.all_tabs_loaded.emit(results)


class AlmDbAsyncLoader(QObject):
    single_tab_loaded = pyqtSignal(int, list)
    all_tabs_loaded = pyqtSignal(dict)
    error = pyqtSignal(int, str)

    def __init__(self, parent: QObject = None):
        super().__init__(parent)
        self._signals = AlmDbLoadSignals()
        self._signals.single_tab_loaded.connect(self.single_tab_loaded)
        self._signals.all_tabs_loaded.connect(self.all_tabs_loaded)
        self._signals.error.connect(self.error)

    def load_tab_data(
        self,
        tab_index: int,
        filter_kwargs: Dict[str, Any],
    ) -> None:
        task = AlmDbSingleTabLoadTask(tab_index, filter_kwargs, self._signals)
        from components.alm.http.alm_task_scheduler import AlmTaskScheduler, TaskPriority, TaskType

        scheduler = self._get_scheduler()
        scheduler.schedule(
            task,
            priority=TaskPriority.HIGH,
            task_type=TaskType.DB_LOAD,
            merge_key=f"db_load_tab_{tab_index}",
        )

    def load_all_tabs_data(
        self,
        tab_indices: List[int],
        filter_kwargs_map: Dict[int, Dict[str, Any]],
    ) -> None:
        task = AlmDbAllTabsLoadTask(tab_indices, filter_kwargs_map, self._signals)
        from components.alm.http.alm_task_scheduler import AlmTaskScheduler, TaskPriority, TaskType

        scheduler = self._get_scheduler()
        scheduler.schedule(
            task,
            priority=TaskPriority.MEDIUM,
            task_type=TaskType.DB_LOAD,
            merge_key="db_load_all_tabs",
        )

    def _get_scheduler(self) -> "AlmTaskScheduler":
        from components.alm.http.alm_task_scheduler import resolve_alm_task_scheduler

        return resolve_alm_task_scheduler(self)
