from __future__ import annotations

from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal


class MemberCardsLoadSignals(QObject):
    counts_loaded = pyqtSignal(list, list, list, list, list)
    error = pyqtSignal(str)


class MemberCardsLoadTask(QRunnable):
    def __init__(
        self,
        work_kwargs: Dict[str, Any],
        defect_kwargs: Dict[str, Any],
        test_case_kwargs: Dict[str, Any],
        test_plan_exec_kwargs: Dict[str, Any],
        signals: MemberCardsLoadSignals,
    ):
        super().__init__()
        self.work_kwargs = work_kwargs
        self.defect_kwargs = defect_kwargs
        self.test_case_kwargs = test_case_kwargs
        self.test_plan_exec_kwargs = test_plan_exec_kwargs
        self.signals = signals

    def run(self) -> None:
        try:
            from components.http.alm_task_db_load import load_member_card_count_bundle
            from components.http.alm_test_plan_case_db import load_test_plan_executor_member_cards

            work_records, defect_records, test_case_records = load_member_card_count_bundle(
                work_kwargs=self.work_kwargs,
                defect_kwargs=self.defect_kwargs,
                test_case_kwargs=self.test_case_kwargs,
            )
            test_plan_exec_records = load_test_plan_executor_member_cards(
                **self.test_plan_exec_kwargs,
            )
            self.signals.counts_loaded.emit(
                work_records,
                defect_records,
                test_case_records,
                test_plan_exec_records,
            )
        except Exception as exc:
            self.signals.error.emit(str(exc))


class AlmMemberCardsAsync(QObject):
    counts_loaded = pyqtSignal(list, list, list, list)
    error = pyqtSignal(str)

    def __init__(self, parent: QObject = None):
        super().__init__(parent)
        self._signals = MemberCardsLoadSignals()
        self._signals.counts_loaded.connect(self._on_counts_loaded)
        self._signals.error.connect(self.error)

    def _on_counts_loaded(
        self,
        work_records: List[Dict[str, Any]],
        defect_records: List[Dict[str, Any]],
        test_case_records: List[Dict[str, Any]],
        test_plan_exec_records: List[Dict[str, Any]],
    ) -> None:
        self.counts_loaded.emit(
            work_records,
            defect_records,
            test_case_records,
            test_plan_exec_records,
        )

    def refresh_member_counts(
        self,
        work_kwargs: Dict[str, Any],
        defect_kwargs: Dict[str, Any],
        test_case_kwargs: Dict[str, Any],
        test_plan_exec_kwargs: Dict[str, Any],
    ) -> None:
        task = MemberCardsLoadTask(
            work_kwargs=work_kwargs,
            defect_kwargs=defect_kwargs,
            test_case_kwargs=test_case_kwargs,
            test_plan_exec_kwargs=test_plan_exec_kwargs,
            signals=self._signals,
        )
        from components.http.alm_task_scheduler import AlmTaskScheduler, TaskPriority, TaskType

        scheduler = self._get_scheduler()
        scheduler.schedule(
            task,
            priority=TaskPriority.HIGH,
            task_type=TaskType.MEMBERS_REFRESH,
            merge_key="members_refresh",
        )

    def _get_scheduler(self) -> "AlmTaskScheduler":
        from components.http.alm_task_scheduler import AlmTaskScheduler

        parent = self.parent()
        if parent is not None and hasattr(parent, "_alm_task_scheduler"):
            return getattr(parent, "_alm_task_scheduler")

        return AlmTaskScheduler()
