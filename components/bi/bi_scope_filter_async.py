from __future__ import annotations

import itertools
from typing import Any, Dict, List

from PyQt6.QtCore import QObject, QRunnable, Qt, pyqtSignal


class BiScopeFilterSignals(QObject):
    creator_options_loaded = pyqtSignal(int, int, list)  # generation, tab_id, options
    assignee_options_loaded = pyqtSignal(int, int, list)
    period_options_loaded = pyqtSignal(int, int, list)
    sprint_options_loaded = pyqtSignal(int, object)  # generation, payload
    month_options_loaded = pyqtSignal(int, object)
    escape_defect_options_loaded = pyqtSignal(int, object)
    escape_year_options_loaded = pyqtSignal(int, object)
    project_options_loaded = pyqtSignal(int, object)
    error = pyqtSignal(int, str, str)  # generation, kind, message


class _BiScopedTask(QRunnable):
    def __init__(self, generation: int, signals: BiScopeFilterSignals):
        super().__init__()
        self.generation = int(generation)
        self.signals = signals


class BiCreatorOptionsLoadTask(_BiScopedTask):
    def __init__(
        self,
        generation: int,
        tab_id: int,
        project_uuid: str,
        project_name: str,
        signals: BiScopeFilterSignals,
    ):
        super().__init__(generation, signals)
        self.tab_id = tab_id
        self.project_uuid = project_uuid
        self.project_name = project_name

    def run(self) -> None:
        try:
            from components.alm.http.alm_task_db_load import load_defect_creator_options

            options = load_defect_creator_options(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
            )
            self.signals.creator_options_loaded.emit(self.generation, self.tab_id, options)
        except Exception as exc:
            self.signals.error.emit(self.generation, "creator_options", str(exc))


class BiAssigneeOptionsLoadTask(_BiScopedTask):
    def __init__(
        self,
        generation: int,
        tab_id: int,
        project_uuid: str,
        project_name: str,
        signals: BiScopeFilterSignals,
    ):
        super().__init__(generation, signals)
        self.tab_id = tab_id
        self.project_uuid = project_uuid
        self.project_name = project_name

    def run(self) -> None:
        try:
            from components.alm.http.alm_task_db_load import load_work_item_assignee_options

            options = load_work_item_assignee_options(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
            )
            self.signals.assignee_options_loaded.emit(self.generation, self.tab_id, options)
        except Exception as exc:
            self.signals.error.emit(self.generation, "assignee_options", str(exc))


class BiPeriodOptionsLoadTask(_BiScopedTask):
    def __init__(
        self,
        generation: int,
        tab_id: int,
        project_uuid: str,
        project_name: str,
        assign_uuids: List[str],
        assign_names: List[str],
        signals: BiScopeFilterSignals,
    ):
        super().__init__(generation, signals)
        self.tab_id = tab_id
        self.project_uuid = project_uuid
        self.project_name = project_name
        self.assign_uuids = assign_uuids
        self.assign_names = assign_names

    def run(self) -> None:
        try:
            from components.alm.http.alm_task_db_load import load_bi_work_item_create_years

            years = load_bi_work_item_create_years(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
                assign_uuids=self.assign_uuids,
                assign_names=self.assign_names,
            )
            self.signals.period_options_loaded.emit(self.generation, self.tab_id, years)
        except Exception as exc:
            self.signals.error.emit(self.generation, "period_options", str(exc))


class BiSprintOptionsLoadTask(_BiScopedTask):
    def __init__(
        self,
        generation: int,
        project_uuid: str,
        project_name: str,
        request_id: int,
        preferred: Dict[str, Any],
        signals: BiScopeFilterSignals,
    ):
        super().__init__(generation, signals)
        self.project_uuid = project_uuid
        self.project_name = project_name
        self.request_id = request_id
        self.preferred = preferred

    def run(self) -> None:
        try:
            from components.alm.http.alm_task_db_load import load_defect_sprint_options

            options = load_defect_sprint_options(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
            )
            self.signals.sprint_options_loaded.emit(
                self.generation,
                {
                    "request_id": self.request_id,
                    "project_uuid": self.project_uuid,
                    "project_name": self.project_name,
                    "options": options,
                    "preferred": self.preferred,
                },
            )
        except Exception as exc:
            self.signals.error.emit(self.generation, "sprint_options", str(exc))


class BiEscapeDefectOptionsLoadTask(_BiScopedTask):
    def __init__(
        self,
        generation: int,
        project_uuid: str,
        project_name: str,
        request_id: int,
        signals: BiScopeFilterSignals,
    ):
        super().__init__(generation, signals)
        self.project_uuid = project_uuid
        self.project_name = project_name
        self.request_id = request_id

    def run(self) -> None:
        try:
            from components.alm.http.alm_task_db_load import (
                load_defect_level_options,
                load_defect_software_problem_category_options,
                load_defect_stage_options,
            )

            categories = load_defect_software_problem_category_options(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
            )
            stages = load_defect_stage_options(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
            )
            levels = load_defect_level_options(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
            )
            self.signals.escape_defect_options_loaded.emit(
                self.generation,
                {
                    "request_id": self.request_id,
                    "project_uuid": self.project_uuid,
                    "project_name": self.project_name,
                    "software_problem_categories": categories,
                    "defect_stages": stages,
                    "defect_levels": levels,
                },
            )
        except Exception as exc:
            self.signals.error.emit(self.generation, "escape_defect_options", str(exc))


class BiEscapeYearOptionsLoadTask(_BiScopedTask):
    def __init__(
        self,
        generation: int,
        project_uuid: str,
        project_name: str,
        owner_uuids: List[str],
        owner_names: List[str],
        request_id: int,
        signals: BiScopeFilterSignals,
    ):
        super().__init__(generation, signals)
        self.project_uuid = project_uuid
        self.project_name = project_name
        self.owner_uuids = owner_uuids
        self.owner_names = owner_names
        self.request_id = request_id

    def run(self) -> None:
        try:
            from components.alm.http.alm_task_db_load import load_defect_create_years

            years = load_defect_create_years(
                project_uuid=self.project_uuid,
                project_name=self.project_name,
                owner_uuids=self.owner_uuids,
                owner_names=self.owner_names,
            )
            self.signals.escape_year_options_loaded.emit(
                self.generation,
                {
                    "request_id": self.request_id,
                    "project_uuid": self.project_uuid,
                    "project_name": self.project_name,
                    "years": years,
                },
            )
        except Exception as exc:
            self.signals.error.emit(self.generation, "escape_year_options", str(exc))


class BiMonthOptionsLoadTask(_BiScopedTask):
    def __init__(
        self,
        generation: int,
        year: int,
        project_uuid: str,
        project_name: str,
        assign_uuids: List[str],
        assign_names: List[str],
        preferred_months: List[str],
        request_id: int,
        signals: BiScopeFilterSignals,
    ):
        super().__init__(generation, signals)
        self.year = year
        self.project_uuid = project_uuid
        self.project_name = project_name
        self.assign_uuids = assign_uuids
        self.assign_names = assign_names
        self.preferred_months = preferred_months
        self.request_id = request_id

    def run(self) -> None:
        try:
            from components.alm.http.alm_task_db_load import load_bi_work_item_create_months

            months = load_bi_work_item_create_months(
                year=self.year,
                project_uuid=self.project_uuid,
                project_name=self.project_name,
                assign_uuids=self.assign_uuids,
                assign_names=self.assign_names,
            )
            self.signals.month_options_loaded.emit(
                self.generation,
                {
                    "request_id": self.request_id,
                    "year": self.year,
                    "months": months,
                    "preferred_months": self.preferred_months,
                },
            )
        except Exception as exc:
            self.signals.error.emit(self.generation, "month_options", str(exc))


class BiProjectOptionsLoadTask(_BiScopedTask):
    def __init__(
        self,
        generation: int,
        preferred: Dict[str, Any],
        signals: BiScopeFilterSignals,
    ):
        super().__init__(generation, signals)
        self.preferred = preferred

    def run(self) -> None:
        try:
            from components.alm.http.alm_task_db_load import load_defect_project_options

            options = load_defect_project_options()
            self.signals.project_options_loaded.emit(
                self.generation,
                {"options": options, "preferred": self.preferred},
            )
        except Exception as exc:
            self.signals.error.emit(self.generation, "project_options", str(exc))


class BiScopeFilterAsyncLoader(QObject):
    creator_options_loaded = pyqtSignal(int, list)
    assignee_options_loaded = pyqtSignal(int, list)
    period_options_loaded = pyqtSignal(int, list)
    sprint_options_loaded = pyqtSignal(object)
    month_options_loaded = pyqtSignal(object)
    escape_defect_options_loaded = pyqtSignal(object)
    escape_year_options_loaded = pyqtSignal(object)
    project_options_loaded = pyqtSignal(object)
    error = pyqtSignal(str, str)

    def __init__(self, parent: QObject = None):
        super().__init__(parent)
        self._generation_seq = itertools.count(1)
        self._latest_by_kind: dict[str, int] = {}
        self._signals = BiScopeFilterSignals(self)
        queued = Qt.ConnectionType.QueuedConnection
        self._signals.creator_options_loaded.connect(self._forward_creator, queued)
        self._signals.assignee_options_loaded.connect(self._forward_assignee, queued)
        self._signals.period_options_loaded.connect(self._forward_period, queued)
        self._signals.sprint_options_loaded.connect(self._forward_sprint, queued)
        self._signals.month_options_loaded.connect(self._forward_month, queued)
        self._signals.escape_defect_options_loaded.connect(self._forward_escape_defect, queued)
        self._signals.escape_year_options_loaded.connect(self._forward_escape_year, queued)
        self._signals.project_options_loaded.connect(self._forward_project, queued)
        self._signals.error.connect(self._forward_error, queued)

    def bump_generation(self) -> int:
        """Invalidate in-flight callbacks; returns a new generation watermark."""
        gen = next(self._generation_seq)
        self._latest_by_kind.clear()
        return gen

    def shutdown(self) -> None:
        self.bump_generation()
        for name in (
            "creator_options_loaded",
            "assignee_options_loaded",
            "period_options_loaded",
            "sprint_options_loaded",
            "month_options_loaded",
            "escape_defect_options_loaded",
            "escape_year_options_loaded",
            "project_options_loaded",
            "error",
        ):
            signal = getattr(self, name, None)
            if signal is not None:
                try:
                    signal.disconnect()
                except (TypeError, RuntimeError):
                    pass

    def _next_generation(self, kind: str) -> int:
        gen = next(self._generation_seq)
        self._latest_by_kind[kind] = gen
        return gen

    def _accept(self, kind: str, generation: int) -> bool:
        return self._latest_by_kind.get(kind) == int(generation)

    def _forward_creator(self, generation: int, tab_id: int, options: list) -> None:
        if not self._accept("creator_options", generation):
            return
        self.creator_options_loaded.emit(tab_id, options)

    def _forward_assignee(self, generation: int, tab_id: int, options: list) -> None:
        if not self._accept("assignee_options", generation):
            return
        self.assignee_options_loaded.emit(tab_id, options)

    def _forward_period(self, generation: int, tab_id: int, years: list) -> None:
        if not self._accept("period_options", generation):
            return
        self.period_options_loaded.emit(tab_id, years)

    def _forward_sprint(self, generation: int, payload: object) -> None:
        if not self._accept("sprint_options", generation):
            return
        self.sprint_options_loaded.emit(payload)

    def _forward_month(self, generation: int, payload: object) -> None:
        if not self._accept("month_options", generation):
            return
        self.month_options_loaded.emit(payload)

    def _forward_escape_defect(self, generation: int, payload: object) -> None:
        if not self._accept("escape_defect_options", generation):
            return
        self.escape_defect_options_loaded.emit(payload)

    def _forward_escape_year(self, generation: int, payload: object) -> None:
        if not self._accept("escape_year_options", generation):
            return
        self.escape_year_options_loaded.emit(payload)

    def _forward_project(self, generation: int, payload: object) -> None:
        if not self._accept("project_options", generation):
            return
        self.project_options_loaded.emit(payload)

    def _forward_error(self, generation: int, kind: str, message: str) -> None:
        if not self._accept(str(kind or ""), generation):
            return
        self.error.emit(kind, message)

    def _schedule(self, task: QRunnable, merge_key: str) -> None:
        from components.alm.http.alm_task_scheduler import TaskPriority, TaskType

        self._get_scheduler().schedule(
            task,
            priority=TaskPriority.HIGH,
            task_type=TaskType.DB_LOAD,
            merge_key=merge_key,
        )

    def load_creator_options(
        self,
        tab_id: int,
        project_uuid: str,
        project_name: str,
    ) -> None:
        gen = self._next_generation("creator_options")
        task = BiCreatorOptionsLoadTask(
            gen, tab_id, project_uuid, project_name, self._signals
        )
        self._schedule(task, f"bi_creator_options_{project_uuid}_{project_name}")

    def load_assignee_options(
        self,
        tab_id: int,
        project_uuid: str,
        project_name: str,
    ) -> None:
        gen = self._next_generation("assignee_options")
        task = BiAssigneeOptionsLoadTask(
            gen, tab_id, project_uuid, project_name, self._signals
        )
        self._schedule(task, f"bi_assignee_options_{project_uuid}_{project_name}")

    def load_period_options(
        self,
        tab_id: int,
        project_uuid: str,
        project_name: str,
        assign_uuids: List[str],
        assign_names: List[str],
    ) -> None:
        gen = self._next_generation("period_options")
        task = BiPeriodOptionsLoadTask(
            gen,
            tab_id,
            project_uuid,
            project_name,
            assign_uuids,
            assign_names,
            self._signals,
        )
        self._schedule(
            task, f"bi_period_options_{project_uuid}_{project_name}_{len(assign_uuids)}"
        )

    def load_sprint_options(
        self,
        project_uuid: str,
        project_name: str,
        request_id: int,
        preferred: Dict[str, Any],
    ) -> None:
        gen = self._next_generation("sprint_options")
        task = BiSprintOptionsLoadTask(
            gen, project_uuid, project_name, request_id, preferred, self._signals
        )
        self._schedule(task, f"bi_sprint_options_{project_uuid}_{project_name}")

    def load_escape_defect_options(
        self,
        project_uuid: str,
        project_name: str,
        request_id: int,
    ) -> None:
        gen = self._next_generation("escape_defect_options")
        task = BiEscapeDefectOptionsLoadTask(
            gen, project_uuid, project_name, request_id, self._signals
        )
        self._schedule(task, f"bi_escape_defect_options_{project_uuid}_{project_name}")

    def load_escape_year_options(
        self,
        *,
        project_uuid: str,
        project_name: str,
        owner_uuids: List[str],
        owner_names: List[str],
        request_id: int,
    ) -> None:
        gen = self._next_generation("escape_year_options")
        task = BiEscapeYearOptionsLoadTask(
            gen,
            project_uuid,
            project_name,
            owner_uuids,
            owner_names,
            request_id,
            self._signals,
        )
        self._schedule(task, f"bi_escape_year_options_{project_uuid}_{project_name}")

    def load_month_options(
        self,
        year: int,
        project_uuid: str,
        project_name: str,
        assign_uuids: List[str],
        assign_names: List[str],
        preferred_months: List[str],
        request_id: int,
    ) -> None:
        gen = self._next_generation("month_options")
        task = BiMonthOptionsLoadTask(
            gen,
            year,
            project_uuid,
            project_name,
            assign_uuids,
            assign_names,
            preferred_months,
            request_id,
            self._signals,
        )
        self._schedule(task, f"bi_month_options_{year}_{project_uuid}")

    def load_project_options(self, preferred: Dict[str, Any] | None = None) -> None:
        gen = self._next_generation("project_options")
        task = BiProjectOptionsLoadTask(gen, dict(preferred or {}), self._signals)
        self._schedule(task, "bi_project_options")

    def _get_scheduler(self):
        from components.alm.http.alm_task_scheduler import resolve_alm_task_scheduler

        return resolve_alm_task_scheduler(self)
