from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from .alm_task_store import (
    save_alm_defect_snapshots,
    save_alm_task_snapshots,
    save_alm_test_case_snapshots,
    save_alm_test_plan_detail_page,
    save_alm_test_plan_snapshots,
)


class AlmSnapshotPersistSignals(QObject):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)


class AlmSnapshotPersistTask(QRunnable):
    """后台写入 ALM 快照，避免阻塞 UI 线程。"""

    def __init__(
        self,
        tasks: list[dict[str, Any]],
        *,
        defect: bool = False,
        test_case: bool = False,
        test_plan: bool = False,
        test_plan_detail: bool = False,
        plan_uuid: str = "",
        replace_plan_cases: bool = False,
        alm_result: dict[str, Any] | None = None,
    ):
        super().__init__()
        self.tasks = list(tasks)
        self.defect = bool(defect)
        self.test_case = bool(test_case)
        self.test_plan = bool(test_plan)
        self.test_plan_detail = bool(test_plan_detail)
        self.plan_uuid = str(plan_uuid or "").strip()
        self.replace_plan_cases = bool(replace_plan_cases)
        self.alm_result = alm_result if isinstance(alm_result, dict) else {}
        self.signals = AlmSnapshotPersistSignals()

    def run(self) -> None:
        try:
            if self.test_plan_detail:
                stats = save_alm_test_plan_detail_page(
                    self.plan_uuid,
                    self.alm_result,
                    self.tasks,
                    replace_cases=self.replace_plan_cases,
                )
            elif self.test_plan:
                stats = save_alm_test_plan_snapshots(self.tasks)
            elif self.test_case:
                stats = save_alm_test_case_snapshots(self.tasks)
            elif self.defect:
                stats = save_alm_defect_snapshots(self.tasks)
            else:
                stats = save_alm_task_snapshots(self.tasks)
            self.signals.finished.emit(stats if isinstance(stats, dict) else {})
        except Exception as exc:
            self.signals.error.emit(str(exc))
