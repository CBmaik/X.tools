from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from components.alm.http.alm_task_store import (
    load_alm_defect_table_rows,
    load_alm_test_case_table_rows,
    load_alm_test_plan_table_rows,
    load_alm_work_item_table_rows,
)
from components.alm.http.alm_ui_constants import AlmTaskRow

ALM_DB_LOAD_WORK_ITEMS = "work_items"
ALM_DB_LOAD_DEFECTS = "defects"
ALM_DB_LOAD_TEST_PLANS = "test_plans"
ALM_DB_LOAD_TEST_CASES = "test_cases"


class AlmDbTableLoadSignals(QObject):
    finished = pyqtSignal(int, list)
    error = pyqtSignal(int, str)


class AlmDbTableLoadTask(QRunnable):
    """后台从 SQLite 加载 ALM 表格行（含 raw_json 解析），避免阻塞 UI 线程。"""

    def __init__(
        self,
        table_kind: str,
        generation: int,
        *,
        filter_kwargs: dict[str, Any] | None = None,
    ) -> None:
        super().__init__()
        self.table_kind = table_kind
        self.generation = int(generation)
        self.filter_kwargs = dict(filter_kwargs or {})
        self.signals = AlmDbTableLoadSignals()

    def run(self) -> None:
        try:
            if self.table_kind == ALM_DB_LOAD_DEFECTS:
                rows: list[AlmTaskRow] = load_alm_defect_table_rows(**self.filter_kwargs)
            elif self.table_kind == ALM_DB_LOAD_TEST_PLANS:
                rows = load_alm_test_plan_table_rows(**self.filter_kwargs)
            elif self.table_kind == ALM_DB_LOAD_TEST_CASES:
                rows = load_alm_test_case_table_rows(**self.filter_kwargs)
            else:
                rows = load_alm_work_item_table_rows(**self.filter_kwargs)
            self.signals.finished.emit(self.generation, rows)
        except Exception as exc:
            self.signals.error.emit(self.generation, str(exc))
