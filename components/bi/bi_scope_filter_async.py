from __future__ import annotations

from typing import Any, Callable, Dict, List, Tuple

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal


class BiScopeFilterSignals(QObject):
    creator_options_loaded = pyqtSignal(int, list)
    period_options_loaded = pyqtSignal(int, list)
    error = pyqtSignal(str, str)


class BiCreatorOptionsLoadTask(QRunnable):
    def __init__(
        self,
        tab_id: int,
        project_uuid: str,
        project_name: str,
        signals: BiScopeFilterSignals,
    ):
        super().__init__()
        self.tab_id = tab_id
        self.project_uuid = project_uuid
        self.project_name = project_name
        self.signals = signals

    def run(self) -> None:
        try:
            from components.http.alm_task_db_load import load_defect_creator_options

            options = load_defect_creator_options(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
            )
            self.signals.creator_options_loaded.emit(self.tab_id, options)
        except Exception as exc:
            self.signals.error.emit("creator_options", str(exc))


class BiPeriodOptionsLoadTask(QRunnable):
    def __init__(
        self,
        tab_id: int,
        project_uuid: str,
        project_name: str,
        assign_uuids: List[str],
        assign_names: List[str],
        signals: BiScopeFilterSignals,
    ):
        super().__init__()
        self.tab_id = tab_id
        self.project_uuid = project_uuid
        self.project_name = project_name
        self.assign_uuids = assign_uuids
        self.assign_names = assign_names
        self.signals = signals

    def run(self) -> None:
        try:
            from components.http.alm_task_db_load import load_bi_work_item_create_years

            years = load_bi_work_item_create_years(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
                assign_uuids=self.assign_uuids,
                assign_names=self.assign_names,
            )
            self.signals.period_options_loaded.emit(self.tab_id, years)
        except Exception as exc:
            self.signals.error.emit("period_options", str(exc))


class BiScopeFilterAsyncLoader(QObject):
    creator_options_loaded = pyqtSignal(int, list)
    period_options_loaded = pyqtSignal(int, list)
    error = pyqtSignal(str, str)

    def __init__(self, parent: QObject = None):
        super().__init__(parent)
        self._signals = BiScopeFilterSignals()
        self._signals.creator_options_loaded.connect(self.creator_options_loaded)
        self._signals.period_options_loaded.connect(self.period_options_loaded)
        self._signals.error.connect(self.error)

    def load_creator_options(
        self,
        tab_id: int,
        project_uuid: str,
        project_name: str,
    ) -> None:
        task = BiCreatorOptionsLoadTask(tab_id, project_uuid, project_name, self._signals)
        from components.http.alm_task_scheduler import AlmTaskScheduler, TaskPriority, TaskType

        scheduler = self._get_scheduler()
        scheduler.schedule(
            task,
            priority=TaskPriority.HIGH,
            task_type=TaskType.DB_LOAD,
            merge_key=f"bi_creator_options_{project_uuid}_{project_name}",
        )

    def load_period_options(
        self,
        tab_id: int,
        project_uuid: str,
        project_name: str,
        assign_uuids: List[str],
        assign_names: List[str],
    ) -> None:
        task = BiPeriodOptionsLoadTask(
            tab_id,
            project_uuid,
            project_name,
            assign_uuids,
            assign_names,
            self._signals,
        )
        from components.http.alm_task_scheduler import AlmTaskScheduler, TaskPriority, TaskType

        scheduler = self._get_scheduler()
        scheduler.schedule(
            task,
            priority=TaskPriority.HIGH,
            task_type=TaskType.DB_LOAD,
            merge_key=f"bi_period_options_{project_uuid}_{project_name}_{len(assign_uuids)}",
        )

    def _get_scheduler(self) -> "AlmTaskScheduler":
        from components.http.alm_task_scheduler import AlmTaskScheduler

        parent = self.parent()
        if parent is not None and hasattr(parent, "_alm_task_scheduler"):
            return getattr(parent, "_alm_task_scheduler")

        return AlmTaskScheduler()
